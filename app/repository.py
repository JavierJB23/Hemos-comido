from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path

from .ingredient_parser import decimal_text
from .models import MealType, Recipe, eligible, overlaps
from .unicode_names import decorative_key, valid_name
from .recipe_notes import RecipeNote, safe_html

SCHEMA_VERSION = 11


class RecipeRepository:
    def __init__(self, path: Path, logger: logging.Logger):
        self.path = path
        self.logger = logger
        existed = path.exists()
        self.logger.info("Base de datos: %s", path)
        self._migrate(existed)
        self.logger.info("SQLite %s correctamente", "abierta" if existed else "creada")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _migrate(self, existed: bool = True) -> None:
        conn = self._connect()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
            current = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
            if current > SCHEMA_VERSION:
                raise RuntimeError(f"La base de datos usa un esquema más nuevo ({current})")
            if current < 1:
                conn.executescript(
                    """
                    CREATE TABLE recipes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                        name TEXT NOT NULL,
                        name_key TEXT NOT NULL,
                        kcal REAL NOT NULL,
                        fingerprint TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL,
                        UNIQUE(meal_type, name_key)
                    );
                    CREATE TABLE recipe_ingredients (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
                        position INTEGER NOT NULL,
                        raw_text TEXT NOT NULL,
                        name TEXT NOT NULL,
                        quantity_value TEXT NULL,
                        unit_raw TEXT NULL,
                        unit_normalized TEXT NULL,
                        parse_status TEXT NOT NULL,
                        UNIQUE(recipe_id, position)
                    );
                    """
                )
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (1, datetime.now(timezone.utc).isoformat()),
                )
                current = 1
            if current < 2:
                conn.executescript(
                    """
                    CREATE TABLE active_weekly_plan (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        start_date TEXT NOT NULL,
                        generation_seed INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE active_weekly_plan_slots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                        day_index INTEGER NOT NULL CHECK(day_index BETWEEN 0 AND 6),
                        slot_date TEXT NOT NULL,
                        meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                        recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE RESTRICT,
                        UNIQUE(plan_id, slot_date, meal_type),
                        UNIQUE(plan_id, day_index, meal_type)
                    );
                    """
                )
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (2, datetime.now(timezone.utc).isoformat()),
                )
                current = 2
            if current < 3:
                conn.executescript(
                    """
                    CREATE TABLE active_plan_pantry (
                        plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                        item_key TEXT NOT NULL,
                        entry_kind TEXT NOT NULL CHECK(entry_kind IN ('QUANTIFIED','PANTRY')),
                        available_quantity TEXT NULL,
                        boolean_have INTEGER NOT NULL DEFAULT 0 CHECK(boolean_have IN (0,1)),
                        unit TEXT NULL,
                        PRIMARY KEY(plan_id, item_key)
                    );
                    CREATE INDEX idx_active_plan_pantry_plan ON active_plan_pantry(plan_id);
                    """
                )
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (3, datetime.now(timezone.utc).isoformat()),
                )
                current = 3
            conn.commit()
            if current < 4:
                self._migrate_v4(conn, existed)
            if current < 5:
                self._migrate_v5(conn, existed)
            if current < 6:
                self._migrate_v6(conn, existed)
            if current < 7:
                self._migrate_v7(conn, existed)
            if current < 8:
                self._migrate_v8(conn, existed)
            if current < 9:
                self._migrate_v9(conn, existed)
            if current < 10:
                self._migrate_v10(conn, existed)
            if current < 11:
                self._migrate_v11(conn, existed)
        finally:
            conn.close()

    def _migrate_v11(self, conn, existed):
        # FIX01 did not record explicit zero; do not infer it or alter stock.
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            with closing(sqlite3.connect(self.path.with_name(self.path.name+".pre-v11-"+stamp+".bak"))) as target:
                conn.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Copia previa a v11 inválida")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ALTER TABLE active_weekly_plan_slots ADD COLUMN ration_manual INTEGER NOT NULL DEFAULT 0 CHECK(ration_manual IN (0,1))")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v11: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)",(11,datetime.now(timezone.utc).isoformat()))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def _migrate_v10(self, conn, existed):
        # SQLite cannot alter an existing CHECK; preserve each original row/ID.
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            with closing(sqlite3.connect(self.path.with_name(self.path.name+".pre-v10-"+stamp+".bak"))) as target:
                conn.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Copia previa a v10 inválida")
        try:
            conn.execute("BEGIN IMMEDIATE")
            seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='active_weekly_plan_slots'").fetchone()
            conn.execute("""CREATE TABLE active_plan_slots_v10 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                day_index INTEGER NOT NULL CHECK(day_index BETWEEN 0 AND 29),
                slot_date TEXT NOT NULL,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE RESTRICT,
                is_locked INTEGER NOT NULL DEFAULT 0 CHECK(is_locked IN (0,1)),
                ration_stored INTEGER NOT NULL DEFAULT 0 CHECK(ration_stored IN (0,1)),
                frozen_used INTEGER NOT NULL DEFAULT 0 CHECK(typeof(frozen_used)='integer' AND frozen_used BETWEEN 0 AND 10),
                UNIQUE(plan_id, slot_date, meal_type), UNIQUE(plan_id, day_index, meal_type))""")
            conn.execute("INSERT INTO active_plan_slots_v10 SELECT id,plan_id,day_index,slot_date,meal_type,recipe_id,is_locked,ration_stored,frozen_used FROM active_weekly_plan_slots")
            conn.execute("DROP TABLE active_weekly_plan_slots")
            conn.execute("ALTER TABLE active_plan_slots_v10 RENAME TO active_weekly_plan_slots")
            if seq is not None:
                conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='active_weekly_plan_slots'", (seq[0],))
                conn.execute("INSERT INTO sqlite_sequence(name,seq) SELECT 'active_weekly_plan_slots',? WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name='active_weekly_plan_slots')", (seq[0],))
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v10: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)",(10,datetime.now(timezone.utc).isoformat()))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def _migrate_v9(self, conn, existed):
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            with closing(sqlite3.connect(self.path.with_name(self.path.name+".pre-v9-"+stamp+".bak"))) as target:
                conn.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                    raise RuntimeError("Copia previa a v9 inválida")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ALTER TABLE active_weekly_plan_slots ADD COLUMN frozen_used INTEGER NOT NULL DEFAULT 0 CHECK(frozen_used BETWEEN 0 AND 2)")
            # Keep the old bool as migrated, non-freezer coverage only.
            conn.execute("CREATE TABLE freezer_inventory(recipe_id INTEGER PRIMARY KEY,data TEXT NOT NULL)")
            if conn.execute("PRAGMA foreign_key_check").fetchall():raise RuntimeError("Migración v9: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)",(9,datetime.now(timezone.utc).isoformat()))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def _migrate_v8(self, conn, existed):
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.path.with_name(self.path.name + ".pre-v8-" + stamp + ".bak")
            with closing(sqlite3.connect(backup)) as target:
                conn.backup(target)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ALTER TABLE active_weekly_plan_slots ADD COLUMN ration_stored INTEGER NOT NULL DEFAULT 0 CHECK(ration_stored IN (0,1))")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v8: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)", (8, datetime.now(timezone.utc).isoformat()))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise

    def _migrate_v4(self, conn, existed):
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.path.with_name(self.path.name + ".pre-v4-" + stamp + ".bak")
            with closing(sqlite3.connect(backup)) as target:
                conn.backup(target)
            self.logger.info("Copia SQLite antes de v4: %s", backup)
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='recipes'").fetchone()
            conn.execute("""CREATE TABLE recipes_v4 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA','DULCES')),
                name TEXT NOT NULL, name_key TEXT NOT NULL, kcal REAL NULL,
                fingerprint TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(meal_type,name_key))""")
            conn.execute("INSERT INTO recipes_v4 SELECT id,meal_type,name,name_key,kcal,fingerprint,created_at,updated_at FROM recipes")
            conn.execute("DROP TABLE recipes")
            conn.execute("ALTER TABLE recipes_v4 RENAME TO recipes")
            if sequence is not None:
                conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='recipes'", (sequence[0],))
                conn.execute("INSERT INTO sqlite_sequence(name,seq) SELECT 'recipes',? WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name='recipes')", (sequence[0],))
            conn.execute("""CREATE TABLE IF NOT EXISTS recipe_notes (
                recipe_id INTEGER PRIMARY KEY REFERENCES recipes(id) ON DELETE CASCADE,
                content TEXT NOT NULL, content_format TEXT NOT NULL DEFAULT 'plain', updated_at TEXT NOT NULL)""")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v4: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)", (4, datetime.now(timezone.utc).isoformat()))
            conn.commit()
            self.logger.info("Migración v4 completada")
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys=ON")

    def _migrate_v5(self, conn, existed):
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.path.with_name(self.path.name + ".pre-v5-" + stamp + ".bak")
            with closing(sqlite3.connect(backup)) as target:
                conn.backup(target)
            self.logger.info("Copia SQLite antes de v5: %s", backup)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ALTER TABLE active_weekly_plan_slots ADD COLUMN is_locked INTEGER NOT NULL DEFAULT 0 CHECK(is_locked IN (0,1))")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v5: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)", (5, datetime.now(timezone.utc).isoformat()))
            conn.commit()
            self.logger.info("Migración v5 completada")
        except Exception:
            conn.rollback()
            raise

    def _migrate_v6(self, conn, existed):
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.path.with_name(self.path.name + ".pre-v6-" + stamp + ".bak")
            with closing(sqlite3.connect(backup)) as target:
                conn.backup(target)
            self.logger.info("Copia SQLite antes de v6: %s", backup)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ALTER TABLE active_weekly_plan ADD COLUMN period_type TEXT NOT NULL DEFAULT 'weekly' CHECK(period_type IN ('weekly','biweekly','monthly'))")
            conn.execute("""CREATE TABLE active_plan_slots_v6 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL REFERENCES active_weekly_plan(id) ON DELETE CASCADE,
                day_index INTEGER NOT NULL CHECK(day_index BETWEEN 0 AND 29),
                slot_date TEXT NOT NULL,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA')),
                recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE RESTRICT,
                is_locked INTEGER NOT NULL DEFAULT 0 CHECK(is_locked IN (0,1)),
                UNIQUE(plan_id, slot_date, meal_type), UNIQUE(plan_id, day_index, meal_type))""")
            conn.execute("INSERT INTO active_plan_slots_v6 SELECT id,plan_id,day_index,slot_date,meal_type,recipe_id,is_locked FROM active_weekly_plan_slots")
            conn.execute("DROP TABLE active_weekly_plan_slots")
            conn.execute("ALTER TABLE active_plan_slots_v6 RENAME TO active_weekly_plan_slots")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v6: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)", (6, datetime.now(timezone.utc).isoformat()))
            conn.commit()
            self.logger.info("Migración v6 completada")
        except Exception:
            conn.rollback()
            raise

    def _migrate_v7(self, conn, existed):
        if existed:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = self.path.with_name(self.path.name + ".pre-v7-" + stamp + ".bak")
            with closing(sqlite3.connect(backup)) as target:
                conn.backup(target)
            self.logger.info("Copia SQLite antes de v7: %s", backup)
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            conn.execute("BEGIN IMMEDIATE")
            sequence = conn.execute("SELECT seq FROM sqlite_sequence WHERE name='recipes'").fetchone()
            conn.execute("""CREATE TABLE recipes_v7 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                meal_type TEXT NOT NULL CHECK(meal_type IN ('COMIDA','CENA','DULCES','COMIDA Y CENA')),
                name TEXT NOT NULL, name_key TEXT NOT NULL, kcal REAL NULL,
                fingerprint TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(meal_type,name_key))""")
            conn.execute("INSERT INTO recipes_v7 SELECT * FROM recipes")
            conn.execute("DROP TABLE recipes")
            conn.execute("ALTER TABLE recipes_v7 RENAME TO recipes")
            if sequence is not None:
                conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='recipes'", (sequence[0],))
                conn.execute("INSERT INTO sqlite_sequence(name,seq) SELECT 'recipes',? WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name='recipes')", (sequence[0],))
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Migración v7: referencias inválidas")
            conn.execute("INSERT INTO schema_migrations VALUES (?,?)", (7, datetime.now(timezone.utc).isoformat()))
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.execute("PRAGMA foreign_keys=ON")

    @staticmethod
    def _matching(conn, meal_type, name_key, exclude=None):
        # Exact legacy match first; decorative/overlapping matches are reviewed,
        # never merged when ambiguous. Existing exclusive categories remain separate.
        rows = [r for r in conn.execute("SELECT * FROM recipes") if r['id'] != exclude and overlaps(r['meal_type'],meal_type) and decorative_key(r['name_key']) == decorative_key(name_key)]
        exact = [r for r in rows if r['meal_type']==meal_type and r['name_key']==name_key]
        if exclude is None and exact:
            return exact[0]
        if len(rows)>1:
            raise ValueError("Hay varias recetas con nombre similar. Revisa la biblioteca antes de continuar.")
        return rows[0] if rows else None

    def import_target(self, recipe):
        """Existing identity and visible name/eligibility win on reimport."""
        from dataclasses import replace
        from .import_service import ImportService
        with closing(self._connect()) as conn:
            row=self._matching(conn,recipe.meal_type,recipe.name_key)
        if row is None:
            return recipe
        kind=MealType(row['meal_type'])
        return replace(recipe,meal_type=kind,name=row['name'],name_key=row['name_key'],fingerprint=ImportService._fingerprint(kind,row['name_key'],recipe.kcal,recipe.ingredients))

    def fingerprint_for(self, meal_type: MealType, name_key: str) -> str | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT fingerprint FROM recipes WHERE meal_type=? AND name_key=?",
                (meal_type.value, name_key),
            ).fetchone()
            return None if row is None else row["fingerprint"]
        finally:
            conn.close()

    @contextmanager
    def transaction(self):
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def apply_import(self, new: list[Recipe], updated: list[Recipe]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.logger.info("Transacción de importación iniciada")
        try:
            with self.transaction() as conn:
                for recipe in new:
                    if not valid_name(recipe.name) or not recipe.name.strip():
                        raise ValueError("Nombre de receta no válido.")
                    if self._matching(conn,recipe.meal_type,recipe.name_key):
                        raise ValueError("Ya existe una receta con nombre similar y categoría compatible.")
                    cur = conn.execute(
                        "INSERT INTO recipes(meal_type,name,name_key,kcal,fingerprint,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                        (recipe.meal_type.value, recipe.name, recipe.name_key, None if recipe.kcal is None else float(recipe.kcal), recipe.fingerprint, now, now),
                    )
                    self._insert_ingredients(conn, int(cur.lastrowid), recipe)
                    self._save_preparation(conn, int(cur.lastrowid), recipe, now)
                for recipe in updated:
                    row = conn.execute(
                        "SELECT id, fingerprint FROM recipes WHERE meal_type=? AND name_key=?",
                        (recipe.meal_type.value, recipe.name_key),
                    ).fetchone()
                    if row is None:
                        raise RuntimeError(f"No se encontró la receta a actualizar: {recipe.name}")
                    rid = int(row["id"])
                    if row["fingerprint"] != recipe.fingerprint:
                        conn.execute(
                            "UPDATE recipes SET name=?, kcal=?, fingerprint=?, updated_at=? WHERE id=?",
                            (recipe.name, None if recipe.kcal is None else float(recipe.kcal), recipe.fingerprint, now, rid),
                        )
                        conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id=?", (rid,))
                        self._insert_ingredients(conn, rid, recipe)
                    self._save_preparation(conn, rid, recipe, now)
            self.logger.info("Transacción completada: COMMIT. Nuevas=%d Actualizadas=%d", len(new), len(updated))
        except Exception as exc:
            self.logger.error("Transacción fallida: ROLLBACK. %s", exc)
            raise

    @staticmethod
    def _insert_ingredients(conn: sqlite3.Connection, recipe_id: int, recipe: Recipe) -> None:
        conn.executemany(
            """
            INSERT INTO recipe_ingredients(recipe_id,position,raw_text,name,quantity_value,unit_raw,unit_normalized,parse_status)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            [
                (
                    recipe_id,
                    ing.position,
                    ing.raw_text,
                    ing.name,
                    decimal_text(ing.quantity),
                    ing.unit_raw,
                    ing.unit_normalized,
                    ing.parse_status,
                )
                for ing in recipe.ingredients
            ],
        )

    def list_recipes(self, meal_type: MealType) -> list[dict]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT r.id, r.name, r.kcal, COUNT(i.id) ingredient_count
                FROM recipes r LEFT JOIN recipe_ingredients i ON i.recipe_id=r.id
                WHERE (r.meal_type=? OR (r.meal_type='COMIDA Y CENA' AND ? IN ('COMIDA','CENA')))
                GROUP BY r.id
                ORDER BY r.name COLLATE NOCASE
                """,
                (meal_type.value,meal_type.value),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_recipe(self, recipe_id: int) -> tuple[dict, list[dict]] | None:
        conn = self._connect()
        try:
            r = conn.execute("SELECT * FROM recipes WHERE id=?", (recipe_id,)).fetchone()
            if r is None:
                return None
            ingredients = conn.execute(
                "SELECT * FROM recipe_ingredients WHERE recipe_id=? ORDER BY position",
                (recipe_id,),
            ).fetchall()
            return dict(r), [dict(i) for i in ingredients]
        finally:
            conn.close()

    @staticmethod
    def _save_preparation(conn, rid, recipe, now):
        if recipe.preparation is None:
            return
        note = RecipeNote(recipe.preparation, recipe.preparation_format)
        RecipeRepository._write_note(conn, rid, note, now, recipe.replace_preparation)

    @staticmethod
    def _write_note(conn, rid, note, now, replace=True):
        content = safe_html(note.content) if note.format == 'html' else note.content
        sql = "INSERT INTO recipe_notes(recipe_id,content,content_format,updated_at) VALUES (?,?,?,?)"
        sql += (" ON CONFLICT(recipe_id) DO UPDATE SET content=excluded.content,content_format=excluded.content_format,updated_at=excluded.updated_at WHERE recipe_notes.content<>excluded.content OR recipe_notes.content_format<>excluded.content_format" if replace else " ON CONFLICT(recipe_id) DO NOTHING")
        conn.execute(sql, (rid, content, note.format, now))

    def note_for(self, rid):
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT content,content_format FROM recipe_notes WHERE recipe_id=?", (rid,)).fetchone()
            return None if row is None else RecipeNote(row[0], row[1])

    def preparation_for(self, rid):
        note = self.note_for(rid)
        return None if note is None else note.content

    def save_note(self, rid, note):
        with self.transaction() as conn:
            self._write_note(conn, rid, note, datetime.now(timezone.utc).isoformat())

    def find_recipe_id(self, meal_type, name_key):
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT id FROM recipes WHERE meal_type=? AND name_key=?", (meal_type.value,name_key)).fetchone()
            return None if row is None else int(row[0])

    def is_active(self, rid):
        with closing(self._connect()) as conn:
            return conn.execute("SELECT 1 FROM active_weekly_plan_slots WHERE recipe_id=?", (rid,)).fetchone() is not None

    def edit_recipe(self, rid, recipe):
        now = datetime.now(timezone.utc).isoformat()
        with self.transaction() as conn:
            old = conn.execute("SELECT meal_type,name_key FROM recipes WHERE id=?", (rid,)).fetchone()
            if old is None:
                raise ValueError("La receta ya no existe.")
            if any(not eligible(recipe.meal_type,row[0]) for row in conn.execute("SELECT meal_type FROM active_weekly_plan_slots WHERE recipe_id=?", (rid,))):
                raise ValueError("Esta receta pertenece al menú activo; no se puede cambiar su categoría.")
            if not valid_name(recipe.name) or not recipe.name.strip():
                raise ValueError("Nombre de receta no válido.")
            if (old["meal_type"],old["name_key"])!=(recipe.meal_type.value,recipe.name_key) and self._matching(conn,recipe.meal_type,recipe.name_key,exclude=rid):
                raise ValueError("Ya existe otra receta con ese nombre y categoría.")
            conn.execute("UPDATE recipes SET meal_type=?,name=?,name_key=?,kcal=?,fingerprint=?,updated_at=? WHERE id=?", (recipe.meal_type.value,recipe.name,recipe.name_key,None if recipe.kcal is None else float(recipe.kcal),recipe.fingerprint,now,rid))
            # Preserve unchanged rows (including legacy normalized values and IDs).
            existing={row['position']:row for row in conn.execute('SELECT * FROM recipe_ingredients WHERE recipe_id=?',(rid,))}
            fields=('raw_text','name','quantity_value','unit_raw','unit_normalized','parse_status')
            positions={ing.position for ing in recipe.ingredients}
            for pos in existing.keys()-positions:
                conn.execute('DELETE FROM recipe_ingredients WHERE recipe_id=? AND position=?',(rid,pos))
            for ing in recipe.ingredients:
                values=(ing.raw_text,ing.name,decimal_text(ing.quantity),ing.unit_raw,ing.unit_normalized,ing.parse_status)
                prior=existing.get(ing.position)
                if prior is None:
                    conn.execute('INSERT INTO recipe_ingredients(recipe_id,position,raw_text,name,quantity_value,unit_raw,unit_normalized,parse_status) VALUES (?,?,?,?,?,?,?,?)',(rid,ing.position,*values))
                elif tuple(prior[f] for f in fields)!=values:
                    conn.execute('UPDATE recipe_ingredients SET raw_text=?,name=?,quantity_value=?,unit_raw=?,unit_normalized=?,parse_status=? WHERE recipe_id=? AND position=?',(*values,rid,ing.position))
            self._save_preparation(conn,rid,recipe,now)

    def delete_recipe(self, rid):
        with self.transaction() as conn:
            if conn.execute("SELECT 1 FROM active_weekly_plan_slots WHERE recipe_id=?", (rid,)).fetchone():
                raise ValueError("Esta receta forma parte del menú activo. Para eliminarla, primero debe dejar de formar parte del menú.")
            from .freezer import read
            if read(conn).get(rid,{}).get("available",0)>0:
                raise ValueError("Esta receta tiene raciones congeladas. Corrige o consume explícitamente el saldo en HEMOS CONGELADO antes de eliminarla.")
            conn.execute("DELETE FROM recipes WHERE id=?", (rid,))
