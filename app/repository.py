from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .ingredient_parser import decimal_text
from .models import MealType, Recipe

SCHEMA_VERSION = 3


class RecipeRepository:
    def __init__(self, path: Path, logger: logging.Logger):
        self.path = path
        self.logger = logger
        existed = path.exists()
        self.logger.info("Base de datos: %s", path)
        self._migrate()
        self.logger.info("SQLite %s correctamente", "abierta" if existed else "creada")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _migrate(self) -> None:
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
        finally:
            conn.close()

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
                    cur = conn.execute(
                        "INSERT INTO recipes(meal_type,name,name_key,kcal,fingerprint,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                        (recipe.meal_type.value, recipe.name, recipe.name_key, float(recipe.kcal), recipe.fingerprint, now, now),
                    )
                    self._insert_ingredients(conn, int(cur.lastrowid), recipe)
                for recipe in updated:
                    row = conn.execute(
                        "SELECT id FROM recipes WHERE meal_type=? AND name_key=?",
                        (recipe.meal_type.value, recipe.name_key),
                    ).fetchone()
                    if row is None:
                        raise RuntimeError(f"No se encontró la receta a actualizar: {recipe.name}")
                    rid = int(row["id"])
                    conn.execute(
                        "UPDATE recipes SET name=?, kcal=?, fingerprint=?, updated_at=? WHERE id=?",
                        (recipe.name, float(recipe.kcal), recipe.fingerprint, now, rid),
                    )
                    conn.execute("DELETE FROM recipe_ingredients WHERE recipe_id=?", (rid,))
                    self._insert_ingredients(conn, rid, recipe)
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
                WHERE r.meal_type=?
                GROUP BY r.id
                ORDER BY r.name COLLATE NOCASE
                """,
                (meal_type.value,),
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
