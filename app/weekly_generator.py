from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from .models import MealType
from .planning_models import PlanSlot, RecipeProfile, WeeklyPlan
from .scoring import WeekScorer


class GenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class GeneratorConfig:
    candidate_count: int = 2000
    elite_fraction: float = 0.05


class WeeklyPlanGenerator:
    def __init__(self, scorer: WeekScorer | None = None, config: GeneratorConfig | None = None):
        self.scorer = scorer or WeekScorer()
        self.config = config or GeneratorConfig()

    def generate(
        self,
        start_date: date,
        comida_profiles: list[RecipeProfile],
        cena_profiles: list[RecipeProfile],
        generation_seed: int,
    ) -> WeeklyPlan:
        if not comida_profiles:
            raise GenerationError("No hay recetas de COMIDA disponibles")
        if not cena_profiles:
            raise GenerationError("No hay recetas de CENA disponibles")
        if any(p.recipe.meal_type != MealType.COMIDA for p in comida_profiles):
            raise GenerationError("El pool COMIDA contiene una receta de otro tipo")
        if any(p.recipe.meal_type != MealType.CENA for p in cena_profiles):
            raise GenerationError("El pool CENA contiene una receta de otro tipo")

        comida_profiles = sorted(comida_profiles, key=lambda p: p.recipe.recipe_id)
        cena_profiles = sorted(cena_profiles, key=lambda p: p.recipe.recipe_id)
        rng = random.Random(int(generation_seed))

        availability = self._availability_context(comida_profiles, cena_profiles)
        candidates: dict[tuple[int, ...], tuple[float, list[RecipeProfile], dict[str, int]]] = {}
        attempts = max(self.config.candidate_count, 1)
        for _ in range(attempts):
            comidas = self._build_sequence(comida_profiles, rng)
            cenas = self._build_sequence(cena_profiles, rng)
            chronological: list[RecipeProfile] = []
            signature: list[int] = []
            for day in range(7):
                chronological.extend((comidas[day], cenas[day]))
                signature.extend((comidas[day].recipe.recipe_id, cenas[day].recipe.recipe_id))
            sig = tuple(signature)
            if sig in candidates:
                continue
            score, group_counts = self.scorer.score(chronological, availability=availability)
            candidates[sig] = (score, chronological, group_counts)

        if not candidates:
            raise GenerationError("No se pudo construir ninguna semana candidata")

        ranked = sorted(candidates.items(), key=lambda item: (item[1][0], item[0]))
        elite_count = max(1, int(len(ranked) * self.config.elite_fraction))
        elite_count = min(elite_count, len(ranked))
        # RNG separado derivado de la seed para que la selección final sea reproducible
        # aunque en el futuro cambie el número de llamadas del constructor de candidatos.
        elite_rng = random.Random(int(generation_seed) ^ 0x5EEDC0DE)
        signature, (score, chronological, group_counts) = elite_rng.choice(ranked[:elite_count])

        slots: list[PlanSlot] = []
        for day in range(7):
            slot_date = start_date + timedelta(days=day)
            comida = chronological[day * 2]
            cena = chronological[day * 2 + 1]
            slots.append(PlanSlot(day, slot_date, MealType.COMIDA, comida.recipe.recipe_id, comida.recipe.name))
            slots.append(PlanSlot(day, slot_date, MealType.CENA, cena.recipe.recipe_id, cena.recipe.name))

        return WeeklyPlan(
            start_date=start_date,
            generation_seed=int(generation_seed),
            slots=tuple(slots),
            score=score,
            candidates_evaluated=len(candidates),
            group_counts=group_counts,
        )


    @staticmethod
    def _availability_context(
        comida_profiles: list[RecipeProfile],
        cena_profiles: list[RecipeProfile],
    ) -> dict:
        from .planning_models import NutritionGroup

        def bounds(pool: list[RecipeProfile], group: NutritionGroup) -> tuple[int, int]:
            n = len(pool)
            with_group = sum(profile.has(group) for profile in pool)
            if n >= 7:
                minimum = max(0, 7 - (n - with_group))
                maximum = min(7, with_group)
                return minimum, maximum
            # En pools pequeños hay repetición. Para no fingir precisión sobre el reparto
            # exacto, conservamos límites seguros.
            if with_group == 0:
                return 0, 0
            if with_group == n:
                return 7, 7
            return 0, 7

        result = {}
        for group in NutritionGroup:
            cmin, cmax = bounds(comida_profiles, group)
            emin, emax = bounds(cena_profiles, group)
            result[group] = (cmin + emin, cmax + emax)
        return result

    def _build_sequence(self, profiles: list[RecipeProfile], rng: random.Random) -> list[RecipeProfile]:
        if len(profiles) >= 7:
            result = rng.sample(profiles, 7)
            rng.shuffle(result)
            return result

        # Reparte exactamente 7 usos de la forma más uniforme posible.
        shuffled = list(profiles)
        rng.shuffle(shuffled)
        base, remainder = divmod(7, len(shuffled))
        counts = {p.recipe.recipe_id: base for p in shuffled}
        for profile in shuffled[:remainder]:
            counts[profile.recipe.recipe_id] += 1

        remaining = counts.copy()
        result: list[RecipeProfile] = []
        previous_id: int | None = None
        profile_by_id = {p.recipe.recipe_id: p for p in shuffled}
        for _ in range(7):
            options = [rid for rid, count in remaining.items() if count > 0 and rid != previous_id]
            if not options:
                options = [rid for rid, count in remaining.items() if count > 0]
            max_count = max(remaining[rid] for rid in options)
            best = [rid for rid in options if remaining[rid] == max_count]
            rid = rng.choice(best)
            result.append(profile_by_id[rid])
            remaining[rid] -= 1
            previous_id = rid
        return result
