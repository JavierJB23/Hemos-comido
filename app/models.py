from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum


class MealType(str, Enum):
    COMIDA = "COMIDA"
    CENA = "CENA"
    DULCES = "DULCES"


@dataclass(frozen=True)
class Ingredient:
    position: int
    raw_text: str
    name: str
    quantity: Decimal | None
    unit_raw: str | None
    unit_normalized: str | None
    parse_status: str = "OK"


@dataclass(frozen=True)
class Recipe:
    meal_type: MealType
    name: str
    name_key: str
    kcal: Decimal | None
    ingredients: tuple[Ingredient, ...]
    fingerprint: str
    preparation: str | None = None
    replace_preparation: bool = False
    preparation_format: str = "plain"


@dataclass(frozen=True)
class ImportIssue:
    level: str
    meal_type: MealType | None
    row: int | None
    recipe_name: str | None
    message: str


@dataclass
class ImportAnalysis:
    source_path: str
    recipes: list[Recipe] = field(default_factory=list)
    issues: list[ImportIssue] = field(default_factory=list)
    detected_counts: dict[MealType, int] = field(default_factory=lambda: {kind: 0 for kind in MealType})
    new_recipes: list[Recipe] = field(default_factory=list)
    unchanged_recipes: list[Recipe] = field(default_factory=list)
    updated_recipes: list[Recipe] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(i.level == "ERROR" for i in self.issues)
