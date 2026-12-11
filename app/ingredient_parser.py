from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

from .models import Ingredient

_SPACE_RE = re.compile(r"\s+")
# Cantidad al final + unidad textual. El nombre puede contener números antes (ej. "0%").
_WITH_UNIT_RE = re.compile(
    r"^(?P<name>.+?)(?:\s*:\s*|\s+)(?P<qty>\d+(?:[\.,]\d+)?)\s*(?P<unit>[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\w./%+-]*(?:\s+[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\w./%+-]*)*)\s*$",
    re.UNICODE,
)
# Cantidad sin unidad solo si hay separador ':' para no confundir números del nombre.
_NO_UNIT_RE = re.compile(r"^(?P<name>.+?)\s*:\s*(?P<qty>\d+(?:[\.,]\d+)?)\s*$", re.UNICODE)
_AL_GUSTO_RE = re.compile(r"^(?P<name>.+?)(?:\s*:\s*|\s+)(?P<unit>al\s+gusto)\s*$", re.IGNORECASE | re.UNICODE)


def normalize_spaces(value: str) -> str:
    return _SPACE_RE.sub(" ", value.strip())


def canonical_text(value: str) -> str:
    value = normalize_spaces(value).casefold()
    return unicodedata.normalize("NFKC", value)


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    normalized = canonical_text(unit).rstrip(".")
    aliases = {
        "unidades": "unidad",
        "unidad": "unidad",
        "uds": "unidad",
        "ud": "unidad",
        "gramos": "g",
        "gramo": "g",
        "g": "g",
        "mililitros": "ml",
        "mililitro": "ml",
        "ml": "ml",
        "rebanadas": "rebanada",
        "rebanada": "rebanada",
        "al gusto": "al gusto",
    }
    return aliases.get(normalized, normalized)


def parse_decimal(value: str) -> Decimal:
    return Decimal(value.replace(",", "."))


def decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def parse_ingredient(raw_line: str, position: int) -> tuple[Ingredient, str | None]:
    raw = raw_line.strip()
    if not raw:
        raise ValueError("No se puede parsear una línea vacía")

    if re.search(r'[¼½¾⅓⅔]|\d/\d|\d\s*[-–]\s*\d|\(\s*\d|\bcada un[oa]\b|\bescurrid[oa]s?\b|^medi[oa]\b|^entre\b',raw,re.I):
        # Import lazily to avoid the import_service / recipe_extraction cycle.
        from .recipe_extraction import _ingredient, culinary_amount, unit
        d=_ingredient(raw)
        if d.quantity and d.name and d.unit:
            try:return Ingredient(position,raw,d.name,culinary_amount(d.quantity)[0],d.unit,unit(d.unit),'OK'),None
            except (ValueError,InvalidOperation):pass
    match = _WITH_UNIT_RE.match(raw)
    if match:
        name = normalize_spaces(match.group("name")).rstrip(":").strip()
        unit_raw = normalize_spaces(match.group("unit"))
        try:
            quantity = parse_decimal(match.group("qty"))
        except InvalidOperation:
            quantity = None
        if name and quantity is not None:
            return Ingredient(
                position=position,
                raw_text=raw,
                name=name,
                quantity=quantity,
                unit_raw=unit_raw,
                unit_normalized=normalize_unit(unit_raw),
                parse_status="OK",
            ), None

    match = _NO_UNIT_RE.match(raw)
    if match:
        name = normalize_spaces(match.group("name")).rstrip(":").strip()
        try:
            quantity = parse_decimal(match.group("qty"))
        except InvalidOperation:
            quantity = None
        if name and quantity is not None:
            return Ingredient(position, raw, name, quantity, None, None, "OK"), None

    match = _AL_GUSTO_RE.match(raw)
    if match:
        name = normalize_spaces(match.group("name")).rstrip(":").strip()
        if name:
            unit_raw = normalize_spaces(match.group("unit"))
            return Ingredient(position, raw, name, None, unit_raw, "al gusto", "OK"), None

    # Se conserva raw_text y un nombre útil para diagnóstico, pero se marca ERROR.
    fallback_name = normalize_spaces(raw).rstrip(":")
    ingredient = Ingredient(position, raw, fallback_name, None, None, None, "ERROR")
    return ingredient, f"No se pudo interpretar cantidad/unidad: {raw}"
