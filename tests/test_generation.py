from __future__ import annotations

import random
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.models import MealType
from app.planning_models import CatalogRecipe, NutritionGroup, RecipeProfile
from app.scoring import WeekScorer
from app.weekly_generator import GenerationError, GeneratorConfig, WeeklyPlanGenerator


def profile(recipe_id: int, meal_type: MealType, groups=(), families=(), carbs=()) -> RecipeProfile:
    r = CatalogRecipe(recipe_id, meal_type, f"R{recipe_id}", 100, ())
    return RecipeProfile(r, frozenset(groups), frozenset(families), frozenset(carbs))


def pools(n_comida=11, n_cena=10):
    comidas = []
    cenas = []
    for i in range(n_comida):
        g = {NutritionGroup.VERDURAS}
        if i % 4 == 0: g |= {NutritionGroup.LEGUMBRES}
        if i % 5 == 0: g |= {NutritionGroup.PESCADO, NutritionGroup.MARINO}
        comidas.append(profile(100 + i, MealType.COMIDA, g, {f"F{i % 5}"}, {"PATATA" if i % 2 else "PASTA"}))
    for i in range(n_cena):
        g = {NutritionGroup.VERDURAS}
        if i % 3 == 0: g |= {NutritionGroup.HUEVO}
        if i % 4 == 0: g |= {NutritionGroup.PESCADO, NutritionGroup.MARINO}
        cenas.append(profile(200 + i, MealType.CENA, g, {f"C{i % 5}"}, {"PAN" if i % 2 else "BONIATO"}))
    return comidas, cenas


class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.generator = WeeklyPlanGenerator(config=GeneratorConfig(candidate_count=350, elite_fraction=0.08))

    def test_a_exact_dates_from_monday(self):
        comidas, cenas = pools()
        plan = self.generator.generate(date(2026, 8, 31), comidas, cenas, 123)
        dates = sorted({slot.slot_date for slot in plan.slots})
        self.assertEqual(dates[0].isoformat(), "2026-08-31")
        self.assertEqual(dates[-1].isoformat(), "2026-09-06")
        self.assertEqual(len(dates), 7)

    def test_b_exact_dates_from_thursday(self):
        comidas, cenas = pools()
        plan = self.generator.generate(date(2026, 9, 3), comidas, cenas, 123)
        dates = sorted({slot.slot_date for slot in plan.slots})
        self.assertEqual(dates[0].isoformat(), "2026-09-03")
        self.assertEqual(dates[-1].isoformat(), "2026-09-09")

    def test_c_seven_unique_when_pool_has_at_least_seven(self):
        comidas, cenas = pools()
        plan = self.generator.generate(date(2026, 8, 31), comidas, cenas, 222)
        self.assertEqual(len({s.recipe_id for s in plan.slots_for(MealType.COMIDA)}), 7)
        self.assertEqual(len({s.recipe_id for s in plan.slots_for(MealType.CENA)}), 7)

    def test_d_pools_never_mix(self):
        comidas, cenas = pools()
        plan = self.generator.generate(date(2026, 8, 31), comidas, cenas, 333)
        comida_ids = {p.recipe.recipe_id for p in comidas}
        cena_ids = {p.recipe.recipe_id for p in cenas}
        self.assertTrue(all(s.recipe_id in comida_ids for s in plan.slots_for(MealType.COMIDA)))
        self.assertTrue(all(s.recipe_id in cena_ids for s in plan.slots_for(MealType.CENA)))

    def test_e_same_seed_same_week(self):
        comidas, cenas = pools()
        p1 = self.generator.generate(date(2026, 8, 31), comidas, cenas, 55555)
        p2 = self.generator.generate(date(2026, 8, 31), list(reversed(comidas)), list(reversed(cenas)), 55555)
        self.assertEqual([(s.meal_type, s.recipe_id) for s in p1.slots], [(s.meal_type, s.recipe_id) for s in p2.slots])

    def test_f_different_seeds_give_variability(self):
        comidas, cenas = pools()
        signatures = set()
        for seed in range(10, 18):
            plan = self.generator.generate(date(2026, 8, 31), comidas, cenas, seed)
            signatures.add(tuple(s.recipe_id for s in plan.slots))
        self.assertGreater(len(signatures), 1)

    def test_g_small_pool_repeats_only_necessary_and_balanced(self):
        comidas, cenas = pools(3, 2)
        plan = self.generator.generate(date(2026, 8, 31), comidas, cenas, 77)
        ci = [s.recipe_id for s in plan.slots_for(MealType.COMIDA)]
        ce = [s.recipe_id for s in plan.slots_for(MealType.CENA)]
        comida_counts = sorted([ci.count(x) for x in set(ci)], reverse=True)
        cena_counts = sorted([ce.count(x) for x in set(ce)], reverse=True)
        self.assertEqual(comida_counts, [3, 2, 2])
        self.assertEqual(cena_counts, [4, 3])

    def test_h_small_pool_avoids_consecutive_when_mathematically_possible(self):
        comidas, cenas = pools(3, 3)
        plan = self.generator.generate(date(2026, 8, 31), comidas, cenas, 888)
        for selected in (plan.slots_for(MealType.COMIDA), plan.slots_for(MealType.CENA)):
            ids = [s.recipe_id for s in selected]
            self.assertTrue(all(a != b for a, b in zip(ids, ids[1:])))

    def test_i_empty_pool_is_controlled_error(self):
        comidas, cenas = pools()
        with self.assertRaises(GenerationError):
            self.generator.generate(date(2026, 8, 31), [], cenas, 1)
        with self.assertRaises(GenerationError):
            self.generator.generate(date(2026, 8, 31), comidas, [], 1)

    def test_j_wrong_type_inside_pool_is_error(self):
        comidas, cenas = pools()
        with self.assertRaises(GenerationError):
            self.generator.generate(date(2026, 8, 31), comidas + [cenas[0]], cenas, 1)


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.scorer = WeekScorer()

    def _week(self, groups_per_slot, family_prefix="X", carbs=None):
        result = []
        carbs = carbs or [set() for _ in groups_per_slot]
        for idx, groups in enumerate(groups_per_slot):
            result.append(profile(idx + 1, MealType.COMIDA, groups, {f"{family_prefix}{idx}"}, carbs[idx]))
        return result

    def test_k_legumes_when_absent_improves_score(self):
        base = [{NutritionGroup.VERDURAS} for _ in range(14)]
        improved = list(base)
        for i in range(4): improved[i] = {NutritionGroup.VERDURAS, NutritionGroup.LEGUMBRES}
        p0, _ = self.scorer.score(self._week(base))
        p1, _ = self.scorer.score(self._week(improved))
        self.assertLess(p1, p0)

    def test_l_excess_red_meat_is_worse(self):
        good = [{NutritionGroup.VERDURAS} for _ in range(14)]
        bad = list(good)
        for i in range(5): bad[i] = {NutritionGroup.CARNE_ROJA, NutritionGroup.CARNE_TOTAL, NutritionGroup.VERDURAS}
        pg, _ = self.scorer.score(self._week(good))
        pb, _ = self.scorer.score(self._week(bad))
        self.assertGreater(pb, pg)

    def test_m_excess_processed_meat_is_worse(self):
        base = [{NutritionGroup.VERDURAS} for _ in range(14)]
        one = list(base); one[0] = {NutritionGroup.CARNE_PROCESADA, NutritionGroup.CARNE_TOTAL, NutritionGroup.VERDURAS}
        many = list(base)
        for i in range(4): many[i] = {NutritionGroup.CARNE_PROCESADA, NutritionGroup.CARNE_TOTAL, NutritionGroup.VERDURAS}
        p1, _ = self.scorer.score(self._week(one))
        p4, _ = self.scorer.score(self._week(many))
        self.assertGreater(p4, p1)

    def test_n_marine_lunch_and_dinner_same_day_is_worse(self):
        separated = [{NutritionGroup.VERDURAS} for _ in range(14)]
        separated[0] |= {NutritionGroup.MARINO, NutritionGroup.PESCADO}
        separated[3] |= {NutritionGroup.MARINO, NutritionGroup.PESCADO}
        together = [{NutritionGroup.VERDURAS} for _ in range(14)]
        together[0] |= {NutritionGroup.MARINO, NutritionGroup.PESCADO}
        together[1] |= {NutritionGroup.MARINO, NutritionGroup.PESCADO}
        ps, _ = self.scorer.score(self._week(separated))
        pt, _ = self.scorer.score(self._week(together))
        self.assertGreater(pt, ps)

    def test_o_varied_carbs_are_better_than_all_potato(self):
        groups = [{NutritionGroup.VERDURAS, NutritionGroup.HIDRATOS} for _ in range(6)] + [{NutritionGroup.VERDURAS} for _ in range(8)]
        potato = [{"PATATA"} for _ in range(6)] + [set() for _ in range(8)]
        varied = [{"PATATA"}, {"PASTA"}, {"PAN"}, {"BONIATO"}, {"PATATA"}, {"PASTA"}] + [set() for _ in range(8)]
        pp, _ = self.scorer.score(self._week(groups, carbs=potato))
        pv, _ = self.scorer.score(self._week(groups, carbs=varied))
        self.assertLess(pv, pp)


if __name__ == "__main__":
    unittest.main(verbosity=2)
