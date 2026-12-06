from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from .models import MealType
from .planning_models import CatalogIngredient, CatalogRecipe, PlanSlot, WeeklyPlan


class SQLiteRecipeCatalogRepository:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def list_catalog_recipes(self, meal_type: MealType) -> list[CatalogRecipe]:
        conn = self._connect()
        try:
            recipes = conn.execute(
                "SELECT id, meal_type, name, kcal FROM recipes WHERE meal_type=? ORDER BY id",
                (meal_type.value,),
            ).fetchall()
            result: list[CatalogRecipe] = []
            for row in recipes:
                ingredients = conn.execute(
                    "SELECT name, raw_text FROM recipe_ingredients WHERE recipe_id=? ORDER BY position",
                    (row["id"],),
                ).fetchall()
                result.append(
                    CatalogRecipe(
                        recipe_id=int(row["id"]),
                        meal_type=MealType(row["meal_type"]),
                        name=row["name"],
                        kcal=None if row["kcal"] is None else float(row["kcal"]),
                        ingredients=tuple(CatalogIngredient(i["name"], i["raw_text"]) for i in ingredients),
                    )
                )
            return result
        finally:
            conn.close()


class SQLiteActiveWeeklyPlanRepository:
    def __init__(self, path: Path, logger: logging.Logger):
        self.path = path
        self.logger = logger

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def load_active(self) -> WeeklyPlan | None:
        conn = self._connect()
        try:
            header = conn.execute(
                "SELECT id, start_date, generation_seed FROM active_weekly_plan WHERE id=1"
            ).fetchone()
            if header is None:
                self.logger.info("PLAN SEMANAL ACTIVO: no existe")
                return None
            rows = conn.execute(
                """
                SELECT s.day_index, s.slot_date, s.meal_type, s.recipe_id, r.name AS recipe_name
                FROM active_weekly_plan_slots s
                JOIN recipes r ON r.id=s.recipe_id
                WHERE s.plan_id=1
                ORDER BY s.day_index, CASE s.meal_type WHEN 'COMIDA' THEN 0 ELSE 1 END
                """
            ).fetchall()
            if len(rows) != 14:
                raise RuntimeError(f"PLAN SEMANAL ACTIVO corrupto: se esperaban 14 slots y hay {len(rows)}")
            slots = tuple(
                PlanSlot(
                    day_index=int(row["day_index"]),
                    slot_date=date.fromisoformat(row["slot_date"]),
                    meal_type=MealType(row["meal_type"]),
                    recipe_id=int(row["recipe_id"]),
                    recipe_name=row["recipe_name"],
                )
                for row in rows
            )
            plan = WeeklyPlan(
                start_date=date.fromisoformat(header["start_date"]),
                generation_seed=int(header["generation_seed"]),
                slots=slots,
            )
            self._validate_plan(plan)
            self.logger.info(
                "PLAN SEMANAL ACTIVO cargado | inicio=%s | seed=%s | slots=14",
                plan.start_date.strftime("%d/%m/%Y"),
                plan.generation_seed,
            )
            return plan
        finally:
            conn.close()

    def replace_active(self, plan: WeeklyPlan) -> None:
        self._validate_plan(plan)
        now = datetime.now(timezone.utc).isoformat()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM active_weekly_plan WHERE id=1")
            conn.execute(
                "INSERT INTO active_weekly_plan(id,start_date,generation_seed,created_at,updated_at) VALUES (1,?,?,?,?)",
                (plan.start_date.isoformat(), int(plan.generation_seed), now, now),
            )
            for slot in plan.slots:
                self._insert_slot(conn, slot)
            conn.commit()
            self.logger.info(
                "PLAN SEMANAL ACTIVO persistido: COMMIT | inicio=%s | seed=%s | slots=14",
                plan.start_date.strftime("%d/%m/%Y"),
                plan.generation_seed,
            )
        except Exception as exc:
            conn.rollback()
            self.logger.error("Persistencia PLAN SEMANAL ACTIVO fallida: ROLLBACK | %s", exc)
            raise
        finally:
            conn.close()

    @staticmethod
    def _insert_slot(conn: sqlite3.Connection, slot: PlanSlot) -> None:
        conn.execute(
            """
            INSERT INTO active_weekly_plan_slots(plan_id,day_index,slot_date,meal_type,recipe_id)
            VALUES (1,?,?,?,?)
            """,
            (slot.day_index, slot.slot_date.isoformat(), slot.meal_type.value, slot.recipe_id),
        )

    @staticmethod
    def _validate_plan(plan: WeeklyPlan) -> None:
        if len(plan.slots) != 14:
            raise ValueError("Un plan semanal debe contener exactamente 14 slots")
        seen: set[tuple[date, MealType]] = set()
        counts = {MealType.COMIDA: 0, MealType.CENA: 0}
        for slot in plan.slots:
            if not 0 <= slot.day_index <= 6:
                raise ValueError("day_index fuera de rango")
            expected = plan.start_date.fromordinal(plan.start_date.toordinal() + slot.day_index)
            if slot.slot_date != expected:
                raise ValueError("La fecha del slot no corresponde a su day_index")
            key = (slot.slot_date, slot.meal_type)
            if key in seen:
                raise ValueError("Slot duplicado por fecha/tipo")
            seen.add(key)
            if slot.meal_type not in counts:
                raise ValueError("El plan solo admite COMIDA y CENA")
            counts[slot.meal_type] += 1
        if counts[MealType.COMIDA] != 7 or counts[MealType.CENA] != 7:
            raise ValueError("El plan debe contener 7 COMIDAS y 7 CENAS")
