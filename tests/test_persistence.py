from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.import_service import ImportService
from app.models import MealType
from app.planning_models import PlanSlot, WeeklyPlan
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.repository import RecipeRepository

FIXTURE = ROOT / "TEST_DATA" / "recetas_aprobadas.xlsx"


def logger():
    log = logging.getLogger("persistence_tests")
    log.handlers.clear(); log.addHandler(logging.NullHandler())
    return log


def make_plan(recipe_ids_comida, recipe_ids_cena, start=date(2026, 8, 31), seed=123) -> WeeklyPlan:
    slots = []
    for day in range(7):
        d = start + timedelta(days=day)
        slots.append(PlanSlot(day, d, MealType.COMIDA, recipe_ids_comida[day], f"C{recipe_ids_comida[day]}"))
        slots.append(PlanSlot(day, d, MealType.CENA, recipe_ids_cena[day], f"D{recipe_ids_cena[day]}"))
    return WeeklyPlan(start, seed, tuple(slots))


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "db.sqlite3"
        self.log = logger()
        self.recipe_repo = RecipeRepository(self.db, self.log)
        imp = ImportService(self.recipe_repo, self.log)
        imp.apply(imp.analyze(str(FIXTURE)))
        self.comida_ids = [r["id"] for r in self.recipe_repo.list_recipes(MealType.COMIDA)][:7]
        self.cena_ids = [r["id"] for r in self.recipe_repo.list_recipes(MealType.CENA)][:7]
        self.repo = SQLiteActiveWeeklyPlanRepository(self.db, self.log)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_schema_v4_exists_without_touching_recipe_counts(self):
        with closing(sqlite3.connect(self.db)) as conn:
            version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
            recipes = conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(version, 11)
        self.assertEqual(recipes, 21)
        self.assertIn("active_weekly_plan", tables)
        self.assertIn("active_weekly_plan_slots", tables)
        self.assertIn("active_plan_pantry", tables)

    def test_b_replace_and_load_preserves_dates_ids_and_seed(self):
        plan = make_plan(self.comida_ids, self.cena_ids, seed=987654)
        self.repo.replace_active(plan)
        loaded = self.repo.load_active()
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.start_date, plan.start_date)
        self.assertEqual(loaded.generation_seed, 987654)
        self.assertEqual([(s.slot_date, s.meal_type, s.recipe_id) for s in loaded.slots], [(s.slot_date, s.meal_type, s.recipe_id) for s in plan.slots])

    def test_c_only_one_active_plan_and_fourteen_slots(self):
        self.repo.replace_active(make_plan(self.comida_ids, self.cena_ids, seed=1))
        self.repo.replace_active(make_plan(list(reversed(self.comida_ids)), list(reversed(self.cena_ids)), date(2026, 9, 3), 2))
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM active_weekly_plan").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM active_weekly_plan_slots").fetchone()[0], 14)

    def test_d_load_none_before_first_plan(self):
        self.assertIsNone(self.repo.load_active())

    def test_e_recipe_update_keeps_reference_and_shows_updated_name(self):
        plan = make_plan(self.comida_ids, self.cena_ids)
        self.repo.replace_active(plan)
        target_id = self.comida_ids[0]
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("UPDATE recipes SET name='Nombre actualizado' WHERE id=?", (target_id,))
            conn.commit()
        loaded = self.repo.load_active()
        slot = next(s for s in loaded.slots if s.recipe_id == target_id)
        self.assertEqual(slot.recipe_name, "Nombre actualizado")

    def test_f_invalid_plan_cannot_be_saved(self):
        plan = WeeklyPlan(date(2026, 8, 31), 1, tuple())
        with self.assertRaises(ValueError):
            self.repo.replace_active(plan)

    def test_g_atomic_rollback_keeps_old_plan(self):
        old = make_plan(self.comida_ids, self.cena_ids, seed=111)
        self.repo.replace_active(old)

        class FailingRepository(SQLiteActiveWeeklyPlanRepository):
            calls = 0
            def _insert_slot(self, conn, slot):
                self.calls += 1
                if self.calls == 5:
                    raise RuntimeError("fallo simulado")
                return SQLiteActiveWeeklyPlanRepository._insert_slot(conn, slot)

        new = make_plan(list(reversed(self.comida_ids)), list(reversed(self.cena_ids)), date(2026, 9, 3), 222)
        with self.assertRaises(RuntimeError):
            FailingRepository(self.db, self.log).replace_active(new)
        loaded = self.repo.load_active()
        self.assertEqual(loaded.generation_seed, 111)
        self.assertEqual(loaded.start_date, date(2026, 8, 31))

    def test_h_migration_from_v1_preserves_block01_data(self):
        # Convertimos una copia de la DB actual en un estado equivalente a schema v1
        # y comprobamos que RecipeRepository aplica v2 + v3 + v4 sin perder BLOCK 01.
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute("DROP TABLE active_plan_pantry")
            conn.execute("DROP TABLE freezer_inventory")
            conn.execute("DROP TABLE active_weekly_plan_slots")
            conn.execute("DROP TABLE active_weekly_plan")
            conn.execute("DELETE FROM schema_migrations WHERE version>=2")
            before = conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
            before_ing = conn.execute("SELECT COUNT(*) FROM recipe_ingredients").fetchone()[0]
            conn.commit()
        RecipeRepository(self.db, self.log)
        with closing(sqlite3.connect(self.db)) as conn:
            after = conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
            after_ing = conn.execute("SELECT COUNT(*) FROM recipe_ingredients").fetchone()[0]
            version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        self.assertEqual((before, before_ing), (after, after_ing))
        self.assertEqual(version, 11)

    def test_i_sqlite_file_can_be_deleted_immediately_after_repository_operations(self):
        # Regresión Windows: todos los repositorios deben liberar sus handles SQLite
        # al terminar cada operación. En Windows, unlink() falla inmediatamente si
        # queda una conexión abierta; en Linux también comprobamos el contrato.
        db = Path(self.tmp.name) / "lifecycle.sqlite3"
        recipe_repo = RecipeRepository(db, self.log)
        imp = ImportService(recipe_repo, self.log)
        imp.apply(imp.analyze(str(FIXTURE)))
        comida_ids = [r["id"] for r in recipe_repo.list_recipes(MealType.COMIDA)][:7]
        cena_ids = [r["id"] for r in recipe_repo.list_recipes(MealType.CENA)][:7]
        plan_repo = SQLiteActiveWeeklyPlanRepository(db, self.log)
        plan_repo.replace_active(make_plan(comida_ids, cena_ids, seed=999))
        loaded = plan_repo.load_active()
        self.assertIsNotNone(loaded)

        # No debe ser necesario llamar close() a los repositorios: son stateless y
        # cada operación cierra su propia conexión antes de retornar.
        db.unlink()
        self.assertFalse(db.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
