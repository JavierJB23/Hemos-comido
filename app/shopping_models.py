from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class RequirementKind(str, Enum):
    QUANTIFIED = "QUANTIFIED"
    PANTRY = "PANTRY"
    UNQUANTIFIED = "UNQUANTIFIED"


@dataclass(frozen=True)
class SourceIngredient:
    recipe_id: int
    name: str
    raw_text: str
    quantity: Decimal | None
    unit_raw: str | None
    unit_normalized: str | None
    parse_status: str


@dataclass(frozen=True)
class ShoppingRequirement:
    key: str
    display_name: str
    kind: RequirementKind
    required_quantity: Decimal | None = None
    unit: str | None = None
    dimension: str | None = None
    pantry_family: str | None = None
    raw_texts: tuple[str, ...] = ()
    approximate: bool = False
    conversion_details: tuple[str, ...] = ()


@dataclass(frozen=True)
class PantryEntry:
    key: str
    kind: RequirementKind
    available_quantity: Decimal | None = None
    have: bool = False
    unit: str | None = None
    approximate: bool = False
    review_required: bool = False
    original_stock: tuple[PantryEntry, ...] = ()


@dataclass(frozen=True)
class ShoppingListItem:
    key: str
    display_name: str
    kind: RequirementKind
    quantity: Decimal | None = None
    unit: str | None = None
    raw_texts: tuple[str, ...] = ()
    approximate: bool = False
    conversion_details: tuple[str, ...] = ()


@dataclass(frozen=True)
class ShoppingList:
    items: tuple[ShoppingListItem, ...]
