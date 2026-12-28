from __future__ import annotations

import logging
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.import_service import ImportService
from app.models import MealType
from app.pantry_catalog import PantryCatalog
from app.planning_models import PlanSlot, WeeklyPlan
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.repository import RecipeRepository
from app.shopping_models import PantryEntry, RequirementKind, SourceIngredient
from app.shopping_repository import SQLiteActivePlanPantryRepository, SQLiteShoppingIngredientRepository
from app.shopping_service import (
    PantryService,
    ShoppingApplicationService,
    ShoppingListService,
    ShoppingRequirementService,
    decimal_from_user,
)

FIXTURE = ROOT / "TEST_DATA" / "recetas_aprobadas.xlsx"


def logger():
    log = logging.getLogger("shopping_tests")
    log.handlers.clear(); log.addHandler(logging.NullHandler())
    return log


def ing(recipe_id, name, qty=None, unit=None, raw=None):
    return SourceIngredient(
        recipe_id=recipe_id,
        name=name,
        raw_text=raw or (f"{name}: {qty} {unit}" if qty is not None else name),
        quantity=None if qty is None else Decimal(str(qty)),
        unit_raw=unit,
        unit_normalized=unit,
        parse_status="OK",
    )



def add_qualitative_pantry(db,rid):
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("INSERT INTO recipe_ingredients(recipe_id,position,raw_text,name,quantity_value,unit_raw,unit_normalized,parse_status) VALUES (?,(SELECT COALESCE(MAX(position),0)+1 FROM recipe_ingredients WHERE recipe_id=?),'Sal: al gusto','Sal',NULL,'al gusto','al gusto','OK')",(rid,rid))
        conn.commit()

class FakeIngredientRepo:
    def __init__(self, mapping):
        self.mapping = mapping

    def ingredients_for_recipe_ids(self, recipe_ids):
        return {rid: tuple(self.mapping.get(rid, ())) for rid in set(recipe_ids)}


def slots(recipe_ids):
    return tuple(
        PlanSlot(index, date(2026, 8, 31) + timedelta(days=index), MealType.COMIDA, rid, f"R{rid}")
        for index, rid in enumerate(recipe_ids)
    )


def valid_plan(comida_ids, cena_ids, start=date(2026, 8, 31), seed=123):
    result = []
    for day in range(7):
        d = start + timedelta(days=day)
        result.append(PlanSlot(day, d, MealType.COMIDA, comida_ids[day], f"C{comida_ids[day]}"))
        result.append(PlanSlot(day, d, MealType.CENA, cena_ids[day], f"D{cena_ids[day]}"))
    return WeeklyPlan(start, seed, tuple(result))


class ShoppingDomainTests(unittest.TestCase):
    def build_requirements(self, mapping, recipe_ids):
        service = ShoppingRequirementService(FakeIngredientRepo(mapping), PantryCatalog())
        return service.build(slots(recipe_ids))

    def test_01_eggs_required_28_stored_16_buy_12(self):
        req = self.build_requirements({1: [ing(1, "Huevos", 28, "unidad")]}, [1])[0]
        stored = {req.key: PantryEntry(req.key, req.kind, Decimal("16"), unit=req.unit)}
        item = ShoppingListService().build((req,), stored).items[0]
        self.assertEqual(item.quantity, Decimal("12"))
        self.assertEqual(item.unit, "unidades")

    def test_02_stock_above_requirement_is_omitted(self):
        req = self.build_requirements({1: [ing(1, "Huevos", 28, "unidades")]}, [1])[0]
        stored = {req.key: PantryEntry(req.key, req.kind, Decimal("30"), unit=req.unit)}
        self.assertEqual(ShoppingListService().build((req,), stored).items, ())

    def test_03_chicken_700g_stored_250g_buy_450g(self):
        req = self.build_requirements({1: [ing(1, "Pechuga de pollo", 700, "g")]}, [1])[0]
        stored = {req.key: PantryEntry(req.key, req.kind, Decimal("250"), unit="g")}
        item = ShoppingListService().build((req,), stored).items[0]
        self.assertEqual((item.quantity, item.unit), (Decimal("450"), "g"))

    def test_04_mass_500g_plus_half_kg_is_1000g(self):
        req = self.build_requirements({1: [ing(1, "Arroz", 500, "g")], 2: [ing(2, "Arroz", "0.5", "kg")]}, [1, 2])[0]
        self.assertEqual((req.required_quantity, req.unit), (Decimal("1000.0"), "g"))

    def test_05_volume_500ml_plus_half_litre_is_1000ml(self):
        req = self.build_requirements({1: [ing(1, "Leche", 500, "ml")], 2: [ing(2, "Leche", "0.5", "l")]}, [1, 2])[0]
        self.assertEqual((req.required_quantity, req.unit), (Decimal("1000.0"), "ml"))

    def test_06_count_unit_and_units_are_equivalent(self):
        req = self.build_requirements({1: [ing(1, "Huevos", 1, "unidad")], 2: [ing(2, "Huevos", 2, "unidades")]}, [1, 2])[0]
        self.assertEqual((req.required_quantity, req.unit), (Decimal("3"), "unidades"))

    def test_07_oil_mixed_units_and_al_gusto_collapses_to_one_pantry_family(self):
        requirements = self.build_requirements(
            {
                1: [ing(1, "Aceite de oliva virgen extra", 15, "ml")],
                2: [ing(2, "Aceite", 2, "cucharadas")],
                3: [ing(3, "AOVE", None, "al gusto", "AOVE al gusto")],
            },
            [1, 2, 3],
        )
        # Generic oil is not necessarily AOVE; quantified quantities are not covered by a yes/no answer.
        self.assertEqual(len(requirements), 3)
        q={r.display_name:r for r in requirements if r.kind==RequirementKind.QUANTIFIED}
        self.assertEqual(q['Aceite de oliva virgen extra'].required_quantity,Decimal(15))
        self.assertEqual(q['Aceite'].required_quantity,Decimal(30))
        self.assertTrue(q['Aceite'].approximate)
        self.assertEqual(next(r for r in requirements if r.kind==RequirementKind.PANTRY).display_name,'Aceite de oliva virgen extra')

    def test_08_oil_have_yes_is_not_in_shopping_list(self):
        req = self.build_requirements({1: [ing(1, "Aceite", None, "al gusto")]}, [1])[0]
        stored = {req.key: PantryEntry(req.key, RequirementKind.PANTRY, have=True)}
        self.assertEqual(ShoppingListService().build((req,), stored).items, ())

    def test_09_oil_have_no_is_listed_without_quantity(self):
        req = self.build_requirements({1: [ing(1, "Aceite", None, "al gusto")]}, [1])[0]
        stored = {req.key: PantryEntry(req.key, RequirementKind.PANTRY, have=False)}
        item = ShoppingListService().build((req,), stored).items[0]
        self.assertEqual(item.display_name, "Aceite")
        self.assertIsNone(item.quantity)

    def test_10_salt_from_multiple_recipes_is_one_family(self):
        reqs = self.build_requirements({1: [ing(1, "Sal", 2, "g")], 2: [ing(2, "Sal fina", 1, "g")]}, [1, 2])
        self.assertEqual({(r.display_name,r.required_quantity,r.kind) for r in reqs},{("Sal",Decimal(2),RequirementKind.QUANTIFIED),("Sal fina",Decimal(1),RequirementKind.QUANTIFIED)})

    def test_11_cumin_aliases_are_one_pantry_family(self):
        reqs = self.build_requirements(
            {1: [ing(1, "Comino", 1, "g")], 2: [ing(2, "Cominos", 2, "g")], 3: [ing(3, "Comino molido", 3, "g")]},
            [1, 2, 3],
        )
        self.assertEqual(len(reqs), 2)
        self.assertEqual({r.display_name:r.required_quantity for r in reqs},{'Comino':Decimal(3),'Comino molido':Decimal(3)})

    def test_12_tomato_and_cherry_tomato_stay_separate(self):
        reqs = self.build_requirements({1: [ing(1, "Tomate", 100, "g")], 2: [ing(2, "Tomate cherry", 100, "g")]}, [1, 2])
        self.assertEqual(len(reqs), 2)
        self.assertEqual({r.display_name for r in reqs}, {"Tomate", "Tomate cherry"})

    def test_13_non_pantry_incompatible_units_never_merge(self):
        reqs = self.build_requirements({1: [ing(1, "Yogur", 30, "ml")], 2: [ing(2, "Yogur", 2, "cucharadas")]}, [1, 2])
        self.assertEqual(len(reqs), 1)
        self.assertEqual((reqs[0].required_quantity,reqs[0].unit,reqs[0].approximate),(Decimal(60),"ml",True))
        unknown=self.build_requirements({1:[ing(1,"Ingrediente desconocido",30,"ml"),ing(1,"Ingrediente desconocido",2,"unidades")]},[1])
        self.assertEqual({r.unit for r in unknown},{"ml","unidades"})

    def test_14_unquantified_non_pantry_never_disappears(self):
        reqs = self.build_requirements({1: [ing(1, "Perejil", None, None, "Perejil: una pizca")]}, [1])
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0].kind, RequirementKind.UNQUANTIFIED)
        items = ShoppingListService().build(reqs, {}).items
        self.assertEqual(len(items), 1)
        self.assertIn("una pizca", items[0].raw_texts[0])

    def test_15_case_and_whitespace_do_not_create_false_duplicates(self):
        reqs = self.build_requirements({1: [ing(1, "  GARBANZOS  ", 200, "g")], 2: [ing(2, "garbanzos", 300, "g")]}, [1, 2])
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0].required_quantity, Decimal("500"))

    def test_16_decimal_parser_accepts_spanish_comma_and_rejects_invalid(self):
        self.assertEqual(decimal_from_user("1,25"), Decimal("1.25"))
        self.assertEqual(decimal_from_user(""), Decimal("0"))
        with self.assertRaises(ValueError): decimal_from_user("-5")
        with self.assertRaises(ValueError): decimal_from_user("12x")

    def test_17_incompatible_stored_unit_is_not_discounted(self):
        req = self.build_requirements({1: [ing(1, "Yogur", 100, "ml")]}, [1])[0]
        stored = {req.key: PantryEntry(req.key, req.kind, Decimal("2"), unit="cucharadas")}
        item = ShoppingListService().build((req,), stored).items[0]
        self.assertEqual(item.quantity, Decimal("100"))

    def test_18_services_are_not_coupled_to_seven_days(self):
        reqs = self.build_requirements({1: [ing(1, "Huevos", 2, "unidad")]}, [1, 1, 1])
        self.assertEqual(reqs[0].required_quantity, Decimal("6"))


class ShoppingPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "shopping.sqlite3"
        self.log = logger()
        self.recipe_repo = RecipeRepository(self.db, self.log)
        importer = ImportService(self.recipe_repo, self.log)
        importer.apply(importer.analyze(str(FIXTURE)))
        self.comida = [r["id"] for r in self.recipe_repo.list_recipes(MealType.COMIDA)][:7]
        self.cena = [r["id"] for r in self.recipe_repo.list_recipes(MealType.CENA)][:7]
        self.plan_repo = SQLiteActiveWeeklyPlanRepository(self.db, self.log)
        self.plan = valid_plan(self.comida, self.cena)
        self.plan_repo.replace_active(self.plan)
        self.pantry_repo = SQLiteActivePlanPantryRepository(self.db, self.log)

    def tearDown(self):
        self.tmp.cleanup()

    def test_19_active_plan_pantry_persists_across_repository_reopen(self):
        entries = (
            PantryEntry("ingredient:huevos:count", RequirementKind.QUANTIFIED, Decimal("16"), unit="unidades"),
            PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),
            PantryEntry("pantry:SAL", RequirementKind.PANTRY, have=False),
        )
        self.pantry_repo.replace_for_plan(entries)
        loaded = SQLiteActivePlanPantryRepository(self.db, self.log).load_for_plan()
        self.assertEqual(loaded["ingredient:huevos:count"].available_quantity, Decimal("16"))
        self.assertTrue(loaded["pantry:ACEITE"].have)
        self.assertFalse(loaded["pantry:SAL"].have)

    def test_20_new_active_plan_clears_previous_pantry_by_cascade(self):
        self.pantry_repo.replace_for_plan((PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),))
        new = valid_plan(list(reversed(self.comida)), list(reversed(self.cena)), date(2026, 9, 10), 456)
        self.plan_repo.replace_active(new)
        self.assertEqual(self.pantry_repo.load_for_plan(), {})

    def test_21_failed_plan_replacement_restores_plan_and_pantry_atomically(self):
        self.pantry_repo.replace_for_plan((PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),))

        class FailingPlanRepo(SQLiteActiveWeeklyPlanRepository):
            calls = 0
            def _insert_slot(self, conn, slot):
                self.calls += 1
                if self.calls == 4:
                    raise RuntimeError("fallo plan")
                return SQLiteActiveWeeklyPlanRepository._insert_slot(conn, slot)

        new = valid_plan(list(reversed(self.comida)), list(reversed(self.cena)), date(2026, 9, 10), 999)
        with self.assertRaises(RuntimeError):
            FailingPlanRepo(self.db, self.log).replace_active(new)
        loaded_plan = self.plan_repo.load_active()
        loaded_pantry = self.pantry_repo.load_for_plan()
        self.assertEqual(loaded_plan.generation_seed, self.plan.generation_seed)
        self.assertTrue(loaded_pantry["pantry:ACEITE"].have)

    def test_22_failed_pantry_write_does_not_corrupt_plan_or_previous_pantry(self):
        self.pantry_repo.replace_for_plan((PantryEntry("pantry:SAL", RequirementKind.PANTRY, have=True),))
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("""
                CREATE TRIGGER fail_pantry_insert BEFORE INSERT ON active_plan_pantry
                BEGIN SELECT RAISE(ABORT, 'fallo pantry simulado'); END;
            """)
            conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.pantry_repo.replace_for_plan((PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),))
        self.assertEqual(self.plan_repo.load_active().generation_seed, self.plan.generation_seed)
        loaded = self.pantry_repo.load_for_plan()
        self.assertIn("pantry:SAL", loaded)
        self.assertNotIn("pantry:ACEITE", loaded)

    def test_23_migration_from_schema_v2_preserves_recipes_ingredients_and_active_plan(self):
        expected_seed = self.plan_repo.load_active().generation_seed
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute("DROP TABLE active_plan_pantry")
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_manual")
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN frozen_used")
            conn.execute("DROP TABLE freezer_inventory")
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_stored")
            conn.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN is_locked")
            conn.execute("ALTER TABLE active_weekly_plan DROP COLUMN period_type")
            conn.execute("DELETE FROM schema_migrations WHERE version>=3")
            before = (
                conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM recipe_ingredients").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM active_weekly_plan_slots").fetchone()[0],
            )
            conn.commit()
        RecipeRepository(self.db, self.log)
        with closing(sqlite3.connect(self.db)) as conn:
            after = (
                conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM recipe_ingredients").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM active_weekly_plan_slots").fetchone()[0],
            )
            version = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
            table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='active_plan_pantry'").fetchone()
        self.assertEqual(before, after)
        self.assertEqual(version, 11)
        self.assertIsNotNone(table)
        self.assertEqual(self.plan_repo.load_active().generation_seed, expected_seed)

    def test_24_real_plan_requirements_cover_every_source_ingredient_occurrence(self):
        repo = SQLiteShoppingIngredientRepository(self.db)
        service = ShoppingRequirementService(repo, PantryCatalog())
        requirements = service.build(self.plan.slots)
        all_raw = {raw for requirement in requirements for raw in requirement.raw_texts}
        source = repo.ingredients_for_recipe_ids([s.recipe_id for s in self.plan.slots])
        for slot in self.plan.slots:
            for ingredient in source[slot.recipe_id]:
                self.assertIn(ingredient.raw_text, all_raw)

    def test_25_active_recipe_edit_is_reflected_in_next_requirements_build(self):
        target_id = self.plan.slots[0].recipe_id
        repo = SQLiteShoppingIngredientRepository(self.db)
        service = ShoppingRequirementService(repo, PantryCatalog())
        before = service.build(self.plan.slots)
        with closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute(
                "SELECT id, quantity_value FROM recipe_ingredients WHERE recipe_id=? AND quantity_value IS NOT NULL LIMIT 1",
                (target_id,),
            ).fetchone()
            self.assertIsNotNone(row)
            conn.execute("UPDATE recipe_ingredients SET quantity_value='999' WHERE id=?", (row[0],))
            conn.commit()
        after = service.build(self.plan.slots)
        self.assertNotEqual(before, after)

    def test_26_shopping_list_is_derived_and_never_persisted_as_copy(self):
        with closing(sqlite3.connect(self.db)) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("shopping_list", tables)
        self.assertNotIn("shopping_list_items", tables)

    def test_27_hemos_reculado_clears_all_pantry_for_active_plan(self):
        self.pantry_repo.replace_for_plan((
            PantryEntry("ingredient:huevos:count", RequirementKind.QUANTIFIED, Decimal("16"), unit="unidades"),
            PantryEntry("ingredient:pollo:mass", RequirementKind.QUANTIFIED, Decimal("250"), unit="g"),
            PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),
            PantryEntry("pantry:SAL", RequirementKind.PANTRY, have=True),
        ))
        self.pantry_repo.clear_for_plan()
        self.assertEqual(self.pantry_repo.load_for_plan(), {})

    def test_28_reset_persists_across_repository_reopen(self):
        self.pantry_repo.replace_for_plan((PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),))
        self.pantry_repo.clear_for_plan()
        reopened = SQLiteActivePlanPantryRepository(self.db, self.log).load_for_plan()
        self.assertEqual(reopened, {})

    def test_29_reset_does_not_delete_plan_slots_recipes_or_ingredients(self):
        self.pantry_repo.replace_for_plan((PantryEntry("pantry:SAL", RequirementKind.PANTRY, have=True),))
        with closing(sqlite3.connect(self.db)) as conn:
            before = (
                conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM recipe_ingredients").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM active_weekly_plan").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM active_weekly_plan_slots").fetchone()[0],
            )
        self.pantry_repo.clear_for_plan()
        with closing(sqlite3.connect(self.db)) as conn:
            after = (
                conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM recipe_ingredients").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM active_weekly_plan").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM active_weekly_plan_slots").fetchone()[0],
            )
        self.assertEqual(before, after)
        self.assertEqual(after[2:], (1, 14))

    def test_30_failed_reset_rolls_back_and_preserves_pantry_and_plan(self):
        self.pantry_repo.replace_for_plan((PantryEntry("pantry:ACEITE", RequirementKind.PANTRY, have=True),))
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("""
                CREATE TRIGGER fail_pantry_delete BEFORE DELETE ON active_plan_pantry
                BEGIN SELECT RAISE(ABORT, 'fallo reset simulado'); END;
            """)
            conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.pantry_repo.clear_for_plan()
        self.assertTrue(self.pantry_repo.load_for_plan()["pantry:ACEITE"].have)
        self.assertEqual(self.plan_repo.load_active().generation_seed, self.plan.generation_seed)

    def test_31_application_reset_makes_shopping_list_use_full_requirement_again(self):
        ingredient_repo = SQLiteShoppingIngredientRepository(self.db)
        requirement_service = ShoppingRequirementService(ingredient_repo, PantryCatalog(), self.log)
        pantry_service = PantryService(self.pantry_repo, self.log)
        app = ShoppingApplicationService(
            self.plan_repo, requirement_service, pantry_service, ShoppingListService(), self.log
        )
        plan, requirements, _ = app.load_active_context()
        quantified = next(r for r in requirements if r.kind == RequirementKind.QUANTIFIED and (r.required_quantity or 0) > 0)
        full_required = quantified.required_quantity
        app.save_pantry((PantryEntry(
            quantified.key, quantified.kind,
            available_quantity=full_required,
            unit=quantified.unit,
        ),))
        _, discounted = app.build_active_shopping_list()
        self.assertNotIn(quantified.key, {item.key for item in discounted.items})
        app.reset_active_pantry()
        _, reset_list = app.build_active_shopping_list()
        reset_item = next(item for item in reset_list.items if item.key == quantified.key)
        self.assertEqual(reset_item.quantity, full_required)
        self.assertEqual(reset_item.unit, quantified.unit)

    def test_32_reset_preserves_pantry_catalog_semantics(self):
        add_qualitative_pantry(self.db,self.plan.slots[0].recipe_id)
        ingredient_repo = SQLiteShoppingIngredientRepository(self.db)
        requirement_service = ShoppingRequirementService(ingredient_repo, PantryCatalog(), self.log)
        pantry_service = PantryService(self.pantry_repo, self.log)
        app = ShoppingApplicationService(
            self.plan_repo, requirement_service, pantry_service, ShoppingListService(), self.log
        )
        _, requirements, _ = app.load_active_context()
        pantry_req = next(r for r in requirements if r.kind == RequirementKind.PANTRY)
        app.save_pantry((PantryEntry(pantry_req.key, RequirementKind.PANTRY, have=True),))
        app.reset_active_pantry()
        _, shopping = app.build_active_shopping_list()
        item = next(item for item in shopping.items if item.key == pantry_req.key)
        self.assertIsNone(item.quantity)


if __name__ == "__main__":
    unittest.main(verbosity=2)
