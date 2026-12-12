from __future__ import annotations

import logging
import sqlite3
from decimal import Decimal
from pathlib import Path
from typing import Sequence

from .shopping_models import PantryEntry, RequirementKind, SourceIngredient


class SQLiteShoppingIngredientRepository:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def ingredients_for_recipe_ids(self, recipe_ids: Sequence[int]) -> dict[int, tuple[SourceIngredient, ...]]:
        conn = self._connect()
        try:
            return self.read_ingredients(conn, recipe_ids)
        finally:
            conn.close()

    @staticmethod
    def read_ingredients(conn, recipe_ids):
        unique_ids = sorted({int(rid) for rid in recipe_ids})
        if not unique_ids:
            return {}
        placeholders = ",".join("?" for _ in unique_ids)
        rows = conn.execute(
            f"""
            SELECT recipe_id, name, raw_text, quantity_value, unit_raw, unit_normalized, parse_status
            FROM recipe_ingredients
            WHERE recipe_id IN ({placeholders})
            ORDER BY recipe_id, position
            """,
            unique_ids,
        ).fetchall()
        result: dict[int, list[SourceIngredient]] = {rid: [] for rid in unique_ids}
        for row in rows:
            quantity = None if row["quantity_value"] in (None, "") else Decimal(str(row["quantity_value"]))
            result[int(row["recipe_id"])].append(
                SourceIngredient(
                    recipe_id=int(row["recipe_id"]),
                    name=row["name"],
                    raw_text=row["raw_text"],
                    quantity=quantity,
                    unit_raw=row["unit_raw"],
                    unit_normalized=row["unit_normalized"],
                    parse_status=row["parse_status"],
                )
            )
        return {rid: tuple(items) for rid, items in result.items()}


class SQLiteActivePlanPantryRepository:
    def __init__(self, path: Path, logger: logging.Logger):
        self.path = path
        self.logger = logger

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def load_for_plan(self, plan_id: int = 1) -> dict[str, PantryEntry]:
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT item_key, entry_kind, available_quantity, boolean_have, unit
                FROM active_plan_pantry
                WHERE plan_id=?
                ORDER BY item_key
                """,
                (plan_id,),
            ).fetchall()
            result: dict[str, PantryEntry] = {}
            for row in rows:
                value = row["available_quantity"]
                result[row["item_key"]] = PantryEntry(
                    key=row["item_key"],
                    kind=RequirementKind(row["entry_kind"]),
                    available_quantity=None if value in (None, "") else Decimal(str(value)),
                    have=bool(row["boolean_have"] or 0),
                    unit=row["unit"],
                )
            self.logger.info("HEMOS ALMACENADO cargado | plan=%s | entradas=%d", plan_id, len(result))
            return result
        finally:
            conn.close()

    def backup_stock(self):
        # SQLite backup includes a consistent snapshot even when WAL is active.
        from datetime import datetime
        import uuid
        target=self.path.with_name(self.path.stem+'.block10-stock-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.sqlite3')
        conn=self._connect(); dest=sqlite3.connect(target)
        try:conn.backup(dest)
        finally:dest.close();conn.close()
        return target

    def replace_for_plan(self, entries: Sequence[PantryEntry], plan_id: int = 1) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT 1 FROM active_weekly_plan WHERE id=?", (plan_id,)).fetchone()
            if exists is None:
                raise RuntimeError("No existe PLAN ACTIVO para guardar HEMOS ALMACENADO")
            conn.execute("DELETE FROM active_plan_pantry WHERE plan_id=?", (plan_id,))
            for entry in entries:
                conn.execute(
                    """
                    INSERT INTO active_plan_pantry(
                        plan_id,item_key,entry_kind,available_quantity,boolean_have,unit
                    ) VALUES (?,?,?,?,?,?)
                    """,
                    (
                        plan_id,
                        entry.key,
                        entry.kind.value,
                        None if entry.available_quantity is None else format(entry.available_quantity.normalize(), "f"),
                        1 if entry.have else 0,
                        entry.unit,
                    ),
                )
            conn.commit()
            self.logger.info("HEMOS ALMACENADO guardado: COMMIT | plan=%s | entradas=%d", plan_id, len(entries))
        except Exception as exc:
            conn.rollback()
            self.logger.error("HEMOS ALMACENADO guardado fallido: ROLLBACK | %s", exc)
            raise
        finally:
            conn.close()

    def clear_for_plan(self, plan_id: int = 1) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT 1 FROM active_weekly_plan WHERE id=?", (plan_id,)).fetchone()
            if exists is None:
                raise RuntimeError("No existe PLAN ACTIVO para borrar HEMOS ALMACENADO")
            conn.execute("DELETE FROM active_plan_pantry WHERE plan_id=?", (plan_id,))
            conn.commit()
            self.logger.info("HEMOS RECULADO: COMMIT | plan=%s | almacenado limpio", plan_id)
        except Exception as exc:
            conn.rollback()
            self.logger.error("HEMOS RECULADO fallido: ROLLBACK | %s", exc)
            raise
        finally:
            conn.close()


def backup_before_block10(path):
    """One local, consistent safety copy before opening an existing installation."""
    import os
    path=Path(path);target=path.with_name(path.name+'.pre-block10-fix01.bak')
    if not path.is_file() or target.exists():return None
    tmp=target.with_suffix('.tmp')
    source=sqlite3.connect(path);destination=sqlite3.connect(tmp)
    try:
        source.backup(destination)
        if destination.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Copia de seguridad SQLite no válida')
    finally:destination.close();source.close()
    os.replace(tmp,target)
    return target
