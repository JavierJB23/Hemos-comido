from __future__ import annotations

import logging
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from . import freezer
from .models import MealType, eligible
from .planning_models import CatalogIngredient, CatalogRecipe, PlanSlot, WeeklyPlan, period_days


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
                "SELECT id, meal_type, name, kcal FROM recipes WHERE (meal_type=? OR (meal_type='COMIDA Y CENA' AND ? IN ('COMIDA','CENA'))) ORDER BY id",
                (meal_type.value,meal_type.value),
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


_UNSET = object()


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
            conn.execute("BEGIN")
            return self._load(conn)
        finally:
            conn.close()

    def _load(self, conn):
        header = conn.execute(
            "SELECT id, start_date, generation_seed, period_type FROM active_weekly_plan WHERE id=1"
        ).fetchone()
        if header is None:
            self.logger.info("PLAN ACTIVO: no existe")
            return None
        rows = conn.execute(
            """
            SELECT s.day_index, s.slot_date, s.meal_type, s.recipe_id, s.is_locked, s.ration_stored, s.frozen_used, s.ration_manual, r.name AS recipe_name
            FROM active_weekly_plan_slots s
            JOIN recipes r ON r.id=s.recipe_id
            WHERE s.plan_id=1
            ORDER BY s.day_index, CASE s.meal_type WHEN 'COMIDA' THEN 0 ELSE 1 END
            """
        ).fetchall()
        if len(rows) != 2 * period_days(header["period_type"]):
            raise RuntimeError(f"PLAN ACTIVO corrupto: número de slots inválido ({len(rows)})")
        slots = tuple(
            PlanSlot(
                day_index=int(row["day_index"]),
                slot_date=date.fromisoformat(row["slot_date"]),
                meal_type=MealType(row["meal_type"]),
                recipe_id=int(row["recipe_id"]),
                recipe_name=row["recipe_name"],
                is_locked=bool(row["is_locked"]),
                ration_stored=bool(row["ration_stored"]),
                frozen_used=int(row["frozen_used"]),
                ration_manual=bool(row["ration_manual"]),
            )
            for row in rows
        )
        plan = WeeklyPlan(
            start_date=date.fromisoformat(header["start_date"]),
            generation_seed=int(header["generation_seed"]),
            slots=slots,
            period_type=header["period_type"],
        )
        self._validate_plan(plan)
        self._validate_categories(conn, plan)
        self.logger.info(
            "PLAN ACTIVO cargado | modalidad=%s | inicio=%s | seed=%s | slots=%d",
            plan.period_type, plan.start_date.strftime("%d/%m/%Y"),
            plan.generation_seed, len(plan.slots),
        )
        return plan


    def replace_active(self, plan: WeeklyPlan, *, expected=_UNSET, allow_history=False) -> None:
        self._validate_plan(plan)
        now = datetime.now(timezone.utc).isoformat()
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = self._load(conn)
            if expected is not _UNSET and current != expected:
                raise RuntimeError("El menú activo ha cambiado; vuelve a intentarlo.")
            self._validate_categories(conn, plan)
            plan=freezer.prepare_replacement(conn,current,plan,allow_history)
            conn.execute("DELETE FROM active_weekly_plan WHERE id=1")
            conn.execute(
                "INSERT INTO active_weekly_plan(id,start_date,generation_seed,created_at,updated_at,period_type) VALUES (1,?,?,?,?,?)",
                (plan.start_date.isoformat(), int(plan.generation_seed), now, now, plan.period_type),
            )
            for slot in plan.slots:
                self._insert_slot(conn, slot)
            conn.commit()
            self.logger.info(
                "PLAN ACTIVO persistido: COMMIT | modalidad=%s | inicio=%s | seed=%s | slots=%d",
                plan.period_type, plan.start_date.strftime("%d/%m/%Y"),
                plan.generation_seed, len(plan.slots),
            )
        except Exception as exc:
            conn.rollback()
            self.logger.error("Persistencia PLAN ACTIVO fallida: ROLLBACK | %s", exc)
            raise
        finally:
            conn.close()

    def update_active(self, expected: WeeklyPlan, plan: WeeklyPlan) -> None:
        """Same-period edit: update slots in place and reconcile stock in one transaction."""
        self._validate_plan(plan)
        if expected.period_key != plan.period_key:
            raise ValueError("La edición debe pertenecer al mismo periodo")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if self._load(conn) != expected:
                raise RuntimeError("El menú activo ha cambiado; vuelve a intentarlo.")
            old = {(s.slot_date, s.meal_type): s for s in expected.slots}
            changes = []
            for slot in plan.slots:
                prior = old[(slot.slot_date, slot.meal_type)]
                if prior.is_locked and prior.recipe_id != slot.recipe_id:
                    raise ValueError("Receta bloqueada")
                if (prior.recipe_id, prior.is_locked) != (slot.recipe_id, slot.is_locked):
                    changes.append((prior, slot))
            if not changes:
                conn.rollback()
                return
            self._validate_categories(conn, plan)
            recipes_changed = any(a.recipe_id != b.recipe_id for a,b in changes)
            freezer.release_replaced(conn,expected,plan)
            for prior, slot in changes:
                conn.execute("UPDATE active_weekly_plan_slots SET recipe_id=?,is_locked=?,ration_stored=CASE WHEN recipe_id=? THEN ration_stored ELSE 0 END,frozen_used=CASE WHEN recipe_id=? THEN frozen_used ELSE 0 END,ration_manual=CASE WHEN recipe_id=? THEN ration_manual ELSE 0 END WHERE plan_id=1 AND slot_date=? AND meal_type=?",
                             (slot.recipe_id,int(slot.is_locked),slot.recipe_id,slot.recipe_id,slot.recipe_id,slot.slot_date.isoformat(),slot.meal_type.value))
            conn.execute("UPDATE active_weekly_plan SET generation_seed=?,updated_at=? WHERE id=1",
                         (plan.generation_seed if recipes_changed else expected.generation_seed, datetime.now(timezone.utc).isoformat()))
            if recipes_changed:
                historical=freezer.read(conn)
                for prior,slot in changes:
                    if prior.recipe_id!=slot.recipe_id:
                        entry=historical.get(slot.recipe_id,{}).get("commitments",{}).get(freezer.key(slot))
                        if entry:conn.execute("UPDATE active_weekly_plan_slots SET frozen_used=? WHERE plan_id=1 AND slot_date=? AND meal_type=?",(entry["count"],slot.slot_date.isoformat(),slot.meal_type.value))
                self._reconcile_pantry(conn, expected, plan)
            conn.commit()
            self.logger.info("Edición del plan: COMMIT | slots=%d | recetas modificadas=%s",len(changes),recipes_changed)
        except Exception:
            conn.rollback()
            self.logger.exception("Edición del plan: ROLLBACK")
            raise
        finally:
            conn.close()

    def set_ration(self, expected: WeeklyPlan, slot_date, meal_type, stored: bool):
        if type(stored) is not bool:
            raise ValueError("Estado de ración no válido")
        conn=self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if self._load(conn)!=expected:
                raise RuntimeError("El menú activo ha cambiado; vuelve a intentarlo.")
            cur=conn.execute("UPDATE active_weekly_plan_slots SET ration_stored=?,ration_manual=0 WHERE frozen_used=0 AND plan_id=1 AND slot_date=? AND meal_type=?",
                (int(stored),slot_date.isoformat(),meal_type.value))
            if cur.rowcount!=1:
                raise ValueError("No existe esa posición del menú")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    @staticmethod
    def _validate_categories(conn, plan):
        for slot in plan.slots:
            row = conn.execute("SELECT meal_type FROM recipes WHERE id=?", (slot.recipe_id,)).fetchone()
            if row is None or not eligible(row[0],slot.meal_type):
                raise ValueError("Receta no disponible o de categoría incompatible")

    @staticmethod
    def _reconcile_pantry(conn, previous, plan):
        from dataclasses import replace
        from .shopping_repository import SQLiteShoppingIngredientRepository
        from .shopping_service import ShoppingRequirementService, _stock_identity
        from .pantry_catalog import PantryCatalog
        from .shopping_models import RequirementKind
        class TransactionIngredients:
            def ingredients_for_recipe_ids(self, ids):
                return SQLiteShoppingIngredientRepository.read_ingredients(conn, ids)
        service = ShoppingRequirementService(TransactionIngredients(), PantryCatalog())
        def keys(slots):
            return {r.key: (r.kind.value, r.unit or "") for r in service.build([replace(s,ration_stored=False,frozen_used=0) for s in slots])
                    if r.kind != RequirementKind.UNQUANTIFIED}
        before, after = keys(previous.slots), keys(plan.slots)
        compatible = {k:v for k,v in after.items() if before.get(k)==v}
        rows = conn.execute("SELECT item_key,entry_kind,unit FROM active_plan_pantry WHERE plan_id=1").fetchall()
        for row in rows:
            if compatible.get(row["item_key"]) != (row["entry_kind"], row["unit"] or ""):
                if row['item_key'].startswith('pantry:') and row['item_key'].count(':')==1 and row['item_key'] not in before:
                    family=row['item_key'].split(':')[1]
                    if any((f:=PantryCatalog().classify(r.display_name)) and f.key==family for r in service.build([replace(s,ration_stored=False,frozen_used=0) for s in plan.slots])):continue
                ident=_stock_identity(row['item_key'])
                if ident is not None and any(_stock_identity(k)==ident for k in after) and row['item_key'] not in before:
                    # Legacy keys (or prior compatible unit changes) remain for explicit reconciliation.
                    continue
                if ident is not None and row['item_key'] in before and row['item_key'] not in after and any(_stock_identity(k)==ident for k in after):
                    continue
                conn.execute("DELETE FROM active_plan_pantry WHERE plan_id=1 AND item_key=?", (row["item_key"],))

    @staticmethod
    def _insert_slot(conn: sqlite3.Connection, slot: PlanSlot) -> None:
        conn.execute(
            """
            INSERT INTO active_weekly_plan_slots(plan_id,day_index,slot_date,meal_type,recipe_id,is_locked,ration_stored,frozen_used,ration_manual)
            VALUES (1,?,?,?,?,?,?,?,?)
            """,
            (slot.day_index, slot.slot_date.isoformat(), slot.meal_type.value, slot.recipe_id, int(slot.is_locked), int(slot.ration_stored),slot.frozen_used,int(slot.ration_manual)),
        )

    @staticmethod
    def _validate_plan(plan: WeeklyPlan) -> None:
        if len(plan.slots) != 2 * plan.days:
            raise ValueError("Número de slots incorrecto para la modalidad")
        seen: set[tuple[date, MealType]] = set()
        counts = {MealType.COMIDA: 0, MealType.CENA: 0}
        used = set()
        for slot in plan.slots:
            if not 0 <= slot.day_index < plan.days:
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
            identity = (slot.slot_date,slot.recipe_id)
            if identity in used: raise ValueError("La misma receta no puede ser comida y cena el mismo día")
            used.add(identity)
        if counts[MealType.COMIDA] != plan.days or counts[MealType.CENA] != plan.days:
            raise ValueError("El plan debe contener una COMIDA y una CENA por día")
