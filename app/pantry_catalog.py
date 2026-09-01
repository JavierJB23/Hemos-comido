from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_SPACE_RE = re.compile(r"\s+")


def normalized_key(value: str) -> str:
    """Conservative textual key: case/Unicode/whitespace only; no semantic stemming."""
    return _SPACE_RE.sub(" ", unicodedata.normalize("NFKC", value).strip().casefold())


def accentless_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", normalized_key(value))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


@dataclass(frozen=True)
class PantryFamily:
    key: str
    display_name: str
    aliases: frozenset[str]


class PantryCatalog:
    """Explicit and intentionally conservative catalog of household pantry families."""

    def __init__(self) -> None:
        families = (
            PantryFamily(
                "ACEITE",
                "Aceite",
                frozenset({
                    "aceite",
                    "aceite de oliva",
                    "aceite de oliva virgen",
                    "aceite de oliva virgen extra",
                    "aove",
                }),
            ),
            PantryFamily("SAL", "Sal", frozenset({"sal", "sal fina", "sal gruesa"})),
            PantryFamily("AGUA", "Agua", frozenset({"agua"})),
            PantryFamily("AZUCAR", "Azúcar", frozenset({"azúcar", "azucar"})),
            PantryFamily("CURRY", "Curry", frozenset({"curry", "curry en polvo"})),
            PantryFamily(
                "COMINO",
                "Comino",
                frozenset({"comino", "cominos", "comino molido"}),
            ),
        )
        self._families = {family.key: family for family in families}
        aliases: dict[str, PantryFamily] = {}
        for family in families:
            for alias in family.aliases:
                aliases[accentless_key(alias)] = family
        self._aliases = aliases

    def classify(self, ingredient_name: str) -> PantryFamily | None:
        return self._aliases.get(accentless_key(ingredient_name))

    def family(self, key: str) -> PantryFamily | None:
        return self._families.get(key)
