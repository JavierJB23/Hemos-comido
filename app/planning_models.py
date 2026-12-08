from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .models import MealType


class NutritionGroup(str, Enum):
    PESCADO = "PESCADO"
    CEFALOPODO_MARISCO = "CEFALOPODO_MARISCO"
    MARINO = "MARINO"
    CARNE_BLANCA = "CARNE_BLANCA"
    CARNE_ROJA = "CARNE_ROJA"
    CARNE_PROCESADA = "CARNE_PROCESADA"
    CARNE_TOTAL = "CARNE_TOTAL"
    LEGUMBRES = "LEGUMBRES"
    HUEVO = "HUEVO"
    VERDURAS = "VERDURAS_HORTALIZAS"
    HIDRATOS = "HIDRATOS"


@dataclass(frozen=True)
class CatalogIngredient:
    name: str
    raw_text: str


@dataclass(frozen=True)
class CatalogRecipe:
    recipe_id: int
    meal_type: MealType
    name: str
    kcal: float | None
    ingredients: tuple[CatalogIngredient, ...]


@dataclass(frozen=True)
class RecipeProfile:
    recipe: CatalogRecipe
    groups: frozenset[NutritionGroup]
    protein_families: frozenset[str] = frozenset()
    carb_sources: frozenset[str] = frozenset()

    def has(self, group: NutritionGroup) -> bool:
        return group in self.groups


@dataclass(frozen=True)
class PlanSlot:
    day_index: int
    slot_date: date
    meal_type: MealType
    recipe_id: int
    recipe_name: str
    is_locked: bool = False


@dataclass(frozen=True)
class WeeklyPlan:
    start_date: date
    generation_seed: int
    slots: tuple[PlanSlot, ...]
    score: float | None = None
    candidates_evaluated: int = 0
    group_counts: dict[str, int] = field(default_factory=dict, compare=False)

    def slots_for(self, meal_type: MealType) -> tuple[PlanSlot, ...]:
        return tuple(slot for slot in self.slots if slot.meal_type == meal_type)

    def by_day(self) -> dict[int, dict[MealType, PlanSlot]]:
        result: dict[int, dict[MealType, PlanSlot]] = {}
        for slot in self.slots:
            result.setdefault(slot.day_index, {})[slot.meal_type] = slot
        return result

    def recipe_counts(self) -> Counter[int]:
        return Counter(slot.recipe_id for slot in self.slots)
