from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from .planning_models import NutritionGroup, RecipeProfile


@dataclass(frozen=True)
class ScoringConfig:
    legumes_range: tuple[int, int] = (3, 4)
    fish_range: tuple[int, int] = (2, 4)
    meat_total_range: tuple[int, int] = (2, 4)
    red_meat_range: tuple[int, int] = (0, 1)
    egg_range: tuple[int, int] = (2, 4)
    marine_range: tuple[int, int] = (3, 5)
    vegetables_min: int = 8


class WeekScorer:
    """Menor puntuación = semana preferible."""

    def __init__(self, config: ScoringConfig | None = None):
        self.config = config or ScoringConfig()

    @staticmethod
    def _range_penalty(value: int, target: tuple[int, int], weight: float) -> float:
        low, high = target
        if value < low:
            return (low - value) * weight
        if value > high:
            return (value - high) * weight
        return 0.0

    def score(
        self,
        chronological_profiles: list[RecipeProfile],
        availability: dict[NutritionGroup, tuple[int, int]] | None = None,
    ) -> tuple[float, dict[str, int]]:
        counts = Counter()
        family_counts = Counter()
        carb_counts = Counter()
        for profile in chronological_profiles:
            for group in profile.groups:
                counts[group.value] += 1
            family_counts.update(profile.protein_families)
            carb_counts.update(profile.carb_sources)

        p = 0.0
        c = self.config

        def feasible(group: NutritionGroup, target: tuple[int, int]) -> tuple[int, int]:
            if not availability or group not in availability:
                return target
            possible_low, possible_high = availability[group]
            low, high = target
            if possible_low > high:
                return (possible_low, possible_low)
            if possible_high < low:
                return (possible_high, possible_high)
            return (max(low, possible_low), min(high, possible_high))

        p += self._range_penalty(counts[NutritionGroup.LEGUMBRES.value], feasible(NutritionGroup.LEGUMBRES, c.legumes_range), 4.0)
        p += self._range_penalty(counts[NutritionGroup.PESCADO.value], feasible(NutritionGroup.PESCADO, c.fish_range), 3.5)
        p += self._range_penalty(counts[NutritionGroup.CARNE_TOTAL.value], feasible(NutritionGroup.CARNE_TOTAL, c.meat_total_range), 3.0)
        p += self._range_penalty(counts[NutritionGroup.CARNE_ROJA.value], feasible(NutritionGroup.CARNE_ROJA, c.red_meat_range), 6.0)
        p += self._range_penalty(counts[NutritionGroup.HUEVO.value], feasible(NutritionGroup.HUEVO, c.egg_range), 3.0)
        p += self._range_penalty(counts[NutritionGroup.MARINO.value], feasible(NutritionGroup.MARINO, c.marine_range), 3.0)
        if counts[NutritionGroup.VERDURAS.value] < c.vegetables_min:
            p += (c.vegetables_min - counts[NutritionGroup.VERDURAS.value]) * 1.5

        processed = counts[NutritionGroup.CARNE_PROCESADA.value]
        if processed > 1:
            p += (processed - 1) * 7.0

        # Comer marino y cenar marino el mismo día.
        for day in range(7):
            first = chronological_profiles[day * 2]
            second = chronological_profiles[day * 2 + 1]
            if first.has(NutritionGroup.MARINO) and second.has(NutritionGroup.MARINO):
                p += 5.0

        # Tres platos cronológicamente consecutivos del mismo grupo amplio.
        broad_groups = (
            NutritionGroup.MARINO,
            NutritionGroup.CARNE_TOTAL,
            NutritionGroup.HUEVO,
            NutritionGroup.LEGUMBRES,
        )
        for idx in range(len(chronological_profiles) - 2):
            triad = chronological_profiles[idx : idx + 3]
            for group in broad_groups:
                if all(profile.has(group) for profile in triad):
                    p += 5.0

        # Misma familia principal repetida de forma insistente.
        for count in family_counts.values():
            if count > 2:
                p += (count - 2) * 3.0
        for idx in range(len(chronological_profiles) - 1):
            common = chronological_profiles[idx].protein_families & chronological_profiles[idx + 1].protein_families
            if common:
                p += 2.0 * len(common)

        # Diversidad de hidratos. Solo penaliza si realmente existen varios platos con hidrato.
        total_carb_occurrences = sum(carb_counts.values())
        unique_carb_sources = len(carb_counts)
        if total_carb_occurrences >= 3:
            if unique_carb_sources == 1:
                p += 6.0
            elif unique_carb_sources == 2:
                p += 2.0
        if carb_counts.get("PATATA", 0) > 3:
            p += (carb_counts["PATATA"] - 3) * 1.5

        return round(p, 4), dict(counts)
