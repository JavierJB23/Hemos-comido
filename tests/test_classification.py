from __future__ import annotations

import logging
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.classification import RecipeClassifier
from app.import_service import ImportService
from app.models import MealType
from app.planning_models import CatalogIngredient, CatalogRecipe, NutritionGroup
from app.planning_repository import SQLiteRecipeCatalogRepository
from app.repository import RecipeRepository

FIXTURE = ROOT / "TEST_DATA" / "recetas_aprobadas.xlsx"


def logger():
    log = logging.getLogger("classification_tests")
    log.handlers.clear()
    log.addHandler(logging.NullHandler())
    return log


def recipe(name: str, *ingredients: str) -> CatalogRecipe:
    return CatalogRecipe(
        recipe_id=1,
        meal_type=MealType.COMIDA,
        name=name,
        kcal=100,
        ingredients=tuple(CatalogIngredient(i, i) for i in ingredients),
    )


class ClassificationTests(unittest.TestCase):
    def setUp(self):
        self.classifier = RecipeClassifier()

    def test_a_fish_is_fish_and_marine(self):
        p = self.classifier.classify(recipe("x", "Salmón"))
        self.assertIn(NutritionGroup.PESCADO, p.groups)
        self.assertIn(NutritionGroup.MARINO, p.groups)

    def test_b_cephalopod_is_separate_but_marine(self):
        p = self.classifier.classify(recipe("x", "Sepia"))
        self.assertIn(NutritionGroup.CEFALOPODO_MARISCO, p.groups)
        self.assertIn(NutritionGroup.MARINO, p.groups)
        self.assertNotIn(NutritionGroup.PESCADO, p.groups)

    def test_c_broth_alone_is_not_white_meat(self):
        p = self.classifier.classify(recipe("x", "Caldo de pollo"))
        self.assertNotIn(NutritionGroup.CARNE_BLANCA, p.groups)
        self.assertNotIn(NutritionGroup.CARNE_TOTAL, p.groups)

    def test_d_chicken_and_bacon_are_separate_categories(self):
        p = self.classifier.classify(recipe("x", "Pechuga de pollo", "Bacon", "Guisantes cocidos", "Cebolla"))
        self.assertIn(NutritionGroup.CARNE_BLANCA, p.groups)
        self.assertIn(NutritionGroup.CARNE_PROCESADA, p.groups)
        self.assertNotIn(NutritionGroup.CARNE_ROJA, p.groups)
        self.assertIn(NutritionGroup.LEGUMBRES, p.groups)
        self.assertIn(NutritionGroup.VERDURAS, p.groups)

    def test_e_green_beans_are_vegetables_not_legumes(self):
        p = self.classifier.classify(recipe("x", "Judías verdes"))
        self.assertIn(NutritionGroup.VERDURAS, p.groups)
        self.assertNotIn(NutritionGroup.LEGUMBRES, p.groups)

    def test_f_lentil_pasta_is_legume_and_pasta_carbohydrate(self):
        p = self.classifier.classify(recipe("x", "Pasta de lentejas"))
        self.assertIn(NutritionGroup.LEGUMBRES, p.groups)
        self.assertIn(NutritionGroup.HIDRATOS, p.groups)
        self.assertIn("PASTA", p.carb_sources)

    def test_g_gazpacho_and_salmorejo_are_vegetables(self):
        for item in ("Gazpacho", "Salmorejo"):
            with self.subTest(item=item):
                p = self.classifier.classify(recipe("x", item))
                self.assertIn(NutritionGroup.VERDURAS, p.groups)

    def test_h_real_library_specific_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "db.sqlite3"
            repo = RecipeRepository(db, logger())
            imp = ImportService(repo, logger())
            imp.apply(imp.analyze(str(FIXTURE)))
            cat = SQLiteRecipeCatalogRepository(db)
            profiles = self.classifier.classify_many(cat.list_catalog_recipes(MealType.COMIDA))
            by_name = {p.recipe.name: p for p in profiles}
            chicken_bacon = by_name["Salteado de pollo con guisantes, bacon y cebolla"]
            self.assertIn(NutritionGroup.CARNE_PROCESADA, chicken_bacon.groups)
            self.assertNotIn(NutritionGroup.CARNE_ROJA, chicken_bacon.groups)
            salmon = by_name["Salmón con boniato y vegetales"]
            self.assertIn(NutritionGroup.PESCADO, salmon.groups)
            self.assertIn("BONIATO", salmon.carb_sources)
            self.assertNotIn(NutritionGroup.VERDURAS, salmon.groups)

    def test_i_real_library_aggregate_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "db.sqlite3"
            repo = RecipeRepository(db, logger())
            imp = ImportService(repo, logger())
            imp.apply(imp.analyze(str(FIXTURE)))
            cat = SQLiteRecipeCatalogRepository(db)
            all_recipes = cat.list_catalog_recipes(MealType.COMIDA) + cat.list_catalog_recipes(MealType.CENA)
            profiles = self.classifier.classify_many(all_recipes)
            counts = Counter(group for p in profiles for group in p.groups)
            self.assertEqual(counts[NutritionGroup.PESCADO], 7)
            self.assertEqual(counts[NutritionGroup.CEFALOPODO_MARISCO], 4)
            self.assertEqual(counts[NutritionGroup.MARINO], 11)
            self.assertEqual(counts[NutritionGroup.CARNE_BLANCA], 4)
            self.assertEqual(counts[NutritionGroup.CARNE_ROJA], 2)
            self.assertEqual(counts[NutritionGroup.CARNE_PROCESADA], 1)
            self.assertEqual(counts[NutritionGroup.LEGUMBRES], 9)
            self.assertEqual(counts[NutritionGroup.HUEVO], 4)
            self.assertEqual(counts[NutritionGroup.VERDURAS], 16)
            self.assertEqual(counts[NutritionGroup.HIDRATOS], 9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
