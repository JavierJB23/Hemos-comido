from __future__ import annotations

from typing import Protocol, Sequence

from .shopping_models import PantryEntry, SourceIngredient


class ShoppingIngredientRepository(Protocol):
    def ingredients_for_recipe_ids(self, recipe_ids: Sequence[int]) -> dict[int, tuple[SourceIngredient, ...]]:
        ...


class ActivePlanPantryRepository(Protocol):
    def load_for_plan(self, plan_id: int = 1) -> dict[str, PantryEntry]:
        ...

    def replace_for_plan(self, entries: Sequence[PantryEntry], plan_id: int = 1) -> None:
        ...

    def clear_for_plan(self, plan_id: int = 1) -> None:
        ...
