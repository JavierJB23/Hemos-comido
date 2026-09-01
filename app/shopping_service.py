from __future__ import annotations

import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Iterable, Sequence

from .planning_models import PlanSlot, WeeklyPlan
from .planning_ports import ActiveWeeklyPlanPort
from .pantry_catalog import PantryCatalog, accentless_key, normalized_key
from .shopping_models import (
    PantryEntry,
    RequirementKind,
    ShoppingList,
    ShoppingListItem,
    ShoppingRequirement,
    SourceIngredient,
)
from .shopping_ports import ActivePlanPantryRepository, ShoppingIngredientRepository


@dataclass(frozen=True)
class UnitSpec:
    dimension: str
    base_unit: str
    factor: Decimal
    normalized_unit: str


_UNIT_ALIASES = {
    "g": UnitSpec("mass", "g", Decimal("1"), "g"),
    "gramo": UnitSpec("mass", "g", Decimal("1"), "g"),
    "gramos": UnitSpec("mass", "g", Decimal("1"), "g"),
    "kg": UnitSpec("mass", "g", Decimal("1000"), "g"),
    "kilogramo": UnitSpec("mass", "g", Decimal("1000"), "g"),
    "kilogramos": UnitSpec("mass", "g", Decimal("1000"), "g"),
    "ml": UnitSpec("volume", "ml", Decimal("1"), "ml"),
    "mililitro": UnitSpec("volume", "ml", Decimal("1"), "ml"),
    "mililitros": UnitSpec("volume", "ml", Decimal("1"), "ml"),
    "l": UnitSpec("volume", "ml", Decimal("1000"), "ml"),
    "litro": UnitSpec("volume", "ml", Decimal("1000"), "ml"),
    "litros": UnitSpec("volume", "ml", Decimal("1000"), "ml"),
    "unidad": UnitSpec("count", "unidades", Decimal("1"), "unidades"),
    "unidades": UnitSpec("count", "unidades", Decimal("1"), "unidades"),
    "ud": UnitSpec("count", "unidades", Decimal("1"), "unidades"),
    "uds": UnitSpec("count", "unidades", Decimal("1"), "unidades"),
    "cucharada": UnitSpec("unit:cucharada", "cucharadas", Decimal("1"), "cucharadas"),
    "cucharadas": UnitSpec("unit:cucharada", "cucharadas", Decimal("1"), "cucharadas"),
    "loncha": UnitSpec("unit:loncha", "lonchas", Decimal("1"), "lonchas"),
    "lonchas": UnitSpec("unit:loncha", "lonchas", Decimal("1"), "lonchas"),
    "rebanada": UnitSpec("unit:rebanada", "rebanadas", Decimal("1"), "rebanadas"),
    "rebanadas": UnitSpec("unit:rebanada", "rebanadas", Decimal("1"), "rebanadas"),
}


def _unit_key(value: str | None) -> str:
    if value is None:
        return ""
    value = normalized_key(value).rstrip(".")
    return value


def unit_spec(unit: str | None) -> UnitSpec:
    key = _unit_key(unit)
    if key in _UNIT_ALIASES:
        return _UNIT_ALIASES[key]
    if not key:
        return UnitSpec("unitless", "", Decimal("1"), "")
    # Unidad no estándar: solo se suma consigo misma. No hay conversiones culinarias.
    return UnitSpec(f"unit:{key}", key, Decimal("1"), key)


def decimal_from_user(value: str) -> Decimal:
    cleaned = value.strip().replace(",", ".")
    if cleaned == "":
        return Decimal("0")
    try:
        result = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("Introduce una cantidad numérica válida") from exc
    if result < 0:
        raise ValueError("La cantidad no puede ser negativa")
    return result


def decimal_text_es(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value.normalize(), "f")
    return text.replace(".", ",")


def display_quantity(quantity: Decimal, unit: str | None) -> tuple[str, str]:
    """Human-friendly display without changing the internal exact/base-unit representation."""
    if unit == "g" and quantity >= Decimal("1000"):
        return decimal_text_es(quantity / Decimal("1000")), "kg"
    if unit == "ml" and quantity >= Decimal("1000"):
        return decimal_text_es(quantity / Decimal("1000")), "l"
    return decimal_text_es(quantity), unit or ""


class ShoppingRequirementService:
    """Pure aggregation service. It is independent from seven-day/weekly assumptions."""

    def __init__(self, ingredient_repository: ShoppingIngredientRepository, pantry_catalog: PantryCatalog, logger=None):
        self.ingredient_repository = ingredient_repository
        self.pantry_catalog = pantry_catalog
        self.logger = logger

    def build(self, slots: Sequence[PlanSlot]) -> tuple[ShoppingRequirement, ...]:
        recipe_ids = [slot.recipe_id for slot in slots]
        ingredients_by_recipe = self.ingredient_repository.ingredients_for_recipe_ids(recipe_ids)

        quantified: dict[str, dict] = {}
        pantry: dict[str, dict] = {}
        unquantified: dict[str, dict] = {}

        for slot in slots:
            for ingredient in ingredients_by_recipe.get(slot.recipe_id, ()):
                family = self.pantry_catalog.classify(ingredient.name)
                if family is not None:
                    key = f"pantry:{family.key}"
                    entry = pantry.setdefault(
                        key,
                        {
                            "display_name": family.display_name,
                            "family": family.key,
                            "raw_texts": [],
                        },
                    )
                    if ingredient.raw_text not in entry["raw_texts"]:
                        entry["raw_texts"].append(ingredient.raw_text)
                    continue

                name_key = accentless_key(ingredient.name)
                if ingredient.quantity is None:
                    raw_key = accentless_key(ingredient.raw_text)
                    key = f"raw:{name_key}:{raw_key}"
                    entry = unquantified.setdefault(
                        key,
                        {"display_name": ingredient.name.strip(), "raw_texts": []},
                    )
                    if ingredient.raw_text not in entry["raw_texts"]:
                        entry["raw_texts"].append(ingredient.raw_text)
                    continue

                spec = unit_spec(ingredient.unit_normalized or ingredient.unit_raw)
                key = f"ingredient:{name_key}:{spec.dimension}"
                base_quantity = ingredient.quantity * spec.factor
                entry = quantified.setdefault(
                    key,
                    {
                        "display_name": ingredient.name.strip(),
                        "quantity": Decimal("0"),
                        "unit": spec.base_unit,
                        "dimension": spec.dimension,
                        "raw_texts": [],
                    },
                )
                entry["quantity"] += base_quantity
                if ingredient.raw_text not in entry["raw_texts"]:
                    entry["raw_texts"].append(ingredient.raw_text)

        result: list[ShoppingRequirement] = []
        for key, data in pantry.items():
            result.append(
                ShoppingRequirement(
                    key=key,
                    display_name=data["display_name"],
                    kind=RequirementKind.PANTRY,
                    pantry_family=data["family"],
                    raw_texts=tuple(data["raw_texts"]),
                )
            )
        for key, data in quantified.items():
            result.append(
                ShoppingRequirement(
                    key=key,
                    display_name=data["display_name"],
                    kind=RequirementKind.QUANTIFIED,
                    required_quantity=data["quantity"],
                    unit=data["unit"],
                    dimension=data["dimension"],
                    raw_texts=tuple(data["raw_texts"]),
                )
            )
        for key, data in unquantified.items():
            result.append(
                ShoppingRequirement(
                    key=key,
                    display_name=data["display_name"],
                    kind=RequirementKind.UNQUANTIFIED,
                    raw_texts=tuple(data["raw_texts"]),
                )
            )

        result.sort(key=lambda req: (accentless_key(req.display_name), req.key))
        if self.logger is not None:
            pantry_count = sum(req.kind == RequirementKind.PANTRY for req in result)
            self.logger.info(
                "Shopping requirements construidos | slots=%d | ingredientes=%d | pantry=%d",
                len(slots),
                len(result),
                pantry_count,
            )
        return tuple(result)


class PantryService:
    def __init__(self, repository: ActivePlanPantryRepository, logger=None):
        self.repository = repository
        self.logger = logger

    def load(self, requirements: Sequence[ShoppingRequirement], plan_id: int = 1) -> dict[str, PantryEntry]:
        saved = self.repository.load_for_plan(plan_id)
        result: dict[str, PantryEntry] = {}
        for requirement in requirements:
            if requirement.kind == RequirementKind.UNQUANTIFIED:
                continue
            existing = saved.get(requirement.key)
            if existing is not None and requirement.kind == RequirementKind.QUANTIFIED:
                if (existing.unit or "") != (requirement.unit or ""):
                    existing = None
            if existing is not None:
                result[requirement.key] = existing
            elif requirement.kind == RequirementKind.PANTRY:
                result[requirement.key] = PantryEntry(requirement.key, requirement.kind, have=False)
            else:
                result[requirement.key] = PantryEntry(
                    requirement.key,
                    requirement.kind,
                    available_quantity=Decimal("0"),
                    unit=requirement.unit,
                )
        return result

    def save(self, entries: Iterable[PantryEntry], plan_id: int = 1) -> None:
        validated: list[PantryEntry] = []
        for entry in entries:
            if entry.kind == RequirementKind.QUANTIFIED:
                quantity = entry.available_quantity or Decimal("0")
                if quantity < 0:
                    raise ValueError("La cantidad almacenada no puede ser negativa")
                validated.append(
                    PantryEntry(entry.key, entry.kind, available_quantity=quantity, have=False, unit=entry.unit)
                )
            elif entry.kind == RequirementKind.PANTRY:
                validated.append(PantryEntry(entry.key, entry.kind, have=bool(entry.have)))
        self.repository.replace_for_plan(validated, plan_id)
        if self.logger is not None:
            self.logger.info("PantryService guardó %d entradas para el plan activo", len(validated))

    def reset(self, plan_id: int = 1) -> None:
        self.repository.clear_for_plan(plan_id)
        if self.logger is not None:
            self.logger.info("PantryService reseteó el almacenado del plan activo")


class ShoppingListService:
    def build(
        self,
        requirements: Sequence[ShoppingRequirement],
        stored: dict[str, PantryEntry],
    ) -> ShoppingList:
        items: list[ShoppingListItem] = []
        for requirement in requirements:
            entry = stored.get(requirement.key)
            if requirement.kind == RequirementKind.PANTRY:
                if entry is not None and entry.have:
                    continue
                items.append(
                    ShoppingListItem(
                        key=requirement.key,
                        display_name=requirement.display_name,
                        kind=requirement.kind,
                    )
                )
                continue

            if requirement.kind == RequirementKind.UNQUANTIFIED:
                items.append(
                    ShoppingListItem(
                        key=requirement.key,
                        display_name=requirement.display_name,
                        kind=requirement.kind,
                        raw_texts=requirement.raw_texts,
                    )
                )
                continue

            required = requirement.required_quantity or Decimal("0")
            available = Decimal("0")
            if entry is not None and entry.kind == RequirementKind.QUANTIFIED:
                # Mismatch = no discount. No implicit conversion of stored incompatible units.
                if (entry.unit or "") == (requirement.unit or ""):
                    available = entry.available_quantity or Decimal("0")
            missing = max(required - available, Decimal("0"))
            if missing == 0:
                continue
            items.append(
                ShoppingListItem(
                    key=requirement.key,
                    display_name=requirement.display_name,
                    kind=requirement.kind,
                    quantity=missing,
                    unit=requirement.unit,
                )
            )

        items.sort(key=lambda item: (accentless_key(item.display_name), item.key))
        return ShoppingList(tuple(items))


class ShoppingApplicationService:
    """Application façade used by UI. All maths/classification stays outside ui.py."""

    def __init__(
        self,
        active_plan_repository: ActiveWeeklyPlanPort,
        requirement_service: ShoppingRequirementService,
        pantry_service: PantryService,
        shopping_list_service: ShoppingListService,
        logger: logging.Logger,
    ) -> None:
        self.active_plan_repository = active_plan_repository
        self.requirement_service = requirement_service
        self.pantry_service = pantry_service
        self.shopping_list_service = shopping_list_service
        self.logger = logger

    def load_active_context(self) -> tuple[WeeklyPlan, tuple[ShoppingRequirement, ...], dict[str, PantryEntry]]:
        plan = self.active_plan_repository.load_active()
        if plan is None:
            raise RuntimeError("No existe un PLAN SEMANAL ACTIVO")
        requirements = self.requirement_service.build(plan.slots)
        stored = self.pantry_service.load(requirements)
        return plan, requirements, stored

    def save_pantry(self, entries: Sequence[PantryEntry]) -> None:
        plan = self.active_plan_repository.load_active()
        if plan is None:
            raise RuntimeError("No existe un PLAN SEMANAL ACTIVO")
        self.pantry_service.save(entries)

    def reset_active_pantry(self) -> None:
        plan = self.active_plan_repository.load_active()
        if plan is None:
            raise RuntimeError("No existe un PLAN SEMANAL ACTIVO")
        self.pantry_service.reset()
        self.logger.info("HEMOS RECULADO aplicado al PLAN SEMANAL ACTIVO")

    def build_active_shopping_list(self) -> tuple[WeeklyPlan, ShoppingList]:
        plan, requirements, stored = self.load_active_context()
        result = self.shopping_list_service.build(requirements, stored)
        self.logger.info("HEMOS COMPRADO calculado | items=%d", len(result.items))
        return plan, result
