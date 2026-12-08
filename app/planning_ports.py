from __future__ import annotations

from typing import Protocol

from .models import MealType
from .planning_models import CatalogRecipe, WeeklyPlan


class RecipeCatalogPort(Protocol):
    def list_catalog_recipes(self, meal_type: MealType) -> list[CatalogRecipe]: ...


class ActiveWeeklyPlanPort(Protocol):
    def load_active(self) -> WeeklyPlan | None: ...
    def replace_active(self, plan: WeeklyPlan, *, expected=...) -> None: ...
    def update_active(self, expected: WeeklyPlan, plan: WeeklyPlan) -> None: ...
