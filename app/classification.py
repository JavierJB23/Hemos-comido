from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .planning_models import CatalogRecipe, NutritionGroup, RecipeProfile


_WORD_SPACE = re.compile(r"\s+")


def normalized(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("_", " ").replace("-", " ")
    return _WORD_SPACE.sub(" ", text).strip()


@dataclass(frozen=True)
class ClassificationCatalog:
    fish_terms: tuple[str, ...] = ("salmon", "merluza", "bacalao", "sardina")
    cephalopod_terms: tuple[str, ...] = ("sepia", "calamar")
    white_meat_terms: tuple[str, ...] = ("pechuga de pollo", "pollo", "pavo")
    red_meat_terms: tuple[str, ...] = ("ternera", "lomo de cerdo", "cerdo")
    processed_meat_terms: tuple[str, ...] = (
        "bacon", "embutido", "chorizo", "salchicha", "jamon cocido", "jamon serrano", "mortadela",
    )
    legume_terms: tuple[str, ...] = ("garbanzo", "lenteja", "alubia", "edamame", "guisante")
    egg_terms: tuple[str, ...] = ("huevo", "claras de huevo")
    vegetable_terms: tuple[str, ...] = (
        "tomate", "calabacin", "berenjena", "cebolla", "pimiento", "zanahoria", "repollo", "champinon",
        "apio", "pepino", "ajo", "judias verdes", "gazpacho", "salmorejo", "ensalada", "vegetales",
    )
    carb_sources: tuple[tuple[str, str], ...] = (
        ("patata", "PATATA"),
        ("boniato", "BONIATO"),
        ("pasta", "PASTA"),
        ("pan", "PAN"),
        ("arroz", "ARROZ"),
        ("cuscus", "CUSCUS"),
        ("quinoa", "QUINOA"),
    )


class RecipeClassifier:
    def __init__(self, catalog: ClassificationCatalog | None = None):
        self.catalog = catalog or ClassificationCatalog()

    @staticmethod
    def _contains(text: str, term: str) -> bool:
        return normalized(term) in text

    def classify(self, recipe: CatalogRecipe) -> RecipeProfile:
        groups: set[NutritionGroup] = set()
        families: set[str] = set()
        carb_sources: set[str] = set()

        for ingredient in recipe.ingredients:
            text = normalized(ingredient.name)
            if not text:
                continue

            fish_match = self._first_match(text, self.catalog.fish_terms)
            if fish_match:
                groups.update((NutritionGroup.PESCADO, NutritionGroup.MARINO))
                families.add(normalized(fish_match).upper().replace(" ", "_"))

            ceph_match = self._first_match(text, self.catalog.cephalopod_terms)
            if ceph_match:
                groups.update((NutritionGroup.CEFALOPODO_MARISCO, NutritionGroup.MARINO))
                family = "CALAMAR" if "calamar" in text else "SEPIA"
                families.add(family)

            processed_match = self._first_match(text, self.catalog.processed_meat_terms)
            if processed_match:
                groups.update((NutritionGroup.CARNE_PROCESADA, NutritionGroup.CARNE_TOTAL))
                families.add(normalized(processed_match).upper().replace(" ", "_"))

            # "Caldo de pollo" no aporta carne blanca por sí mismo.
            is_broth_only = text.startswith("caldo de pollo")
            white_match = None if is_broth_only else self._first_match(text, self.catalog.white_meat_terms)
            if white_match:
                groups.update((NutritionGroup.CARNE_BLANCA, NutritionGroup.CARNE_TOTAL))
                families.add("POLLO" if "pollo" in text else normalized(white_match).upper().replace(" ", "_"))

            # Carne procesada no debe contarse como CARNE_ROJA aunque contenga términos cárnicos.
            red_match = None if processed_match else self._first_match(text, self.catalog.red_meat_terms)
            if red_match:
                groups.update((NutritionGroup.CARNE_ROJA, NutritionGroup.CARNE_TOTAL))
                if "ternera" in text:
                    families.add("TERNERA")
                elif "cerdo" in text:
                    families.add("CERDO")
                else:
                    families.add(normalized(red_match).upper().replace(" ", "_"))

            # "Judías verdes" son hortaliza, no legumbre para este sistema.
            if "judias verdes" not in text:
                legume_match = self._first_match(text, self.catalog.legume_terms)
                if legume_match:
                    groups.add(NutritionGroup.LEGUMBRES)
                    if "garban" in text:
                        families.add("GARBANZO")
                    elif "lentej" in text:
                        families.add("LENTEJA")
                    elif "alubia" in text:
                        families.add("ALUBIA")
                    elif "edamame" in text:
                        families.add("EDAMAME")
                    elif "guisante" in text:
                        families.add("GUISANTE")

            if self._first_match(text, self.catalog.egg_terms):
                groups.add(NutritionGroup.HUEVO)
                families.add("HUEVO")

            if self._first_match(text, self.catalog.vegetable_terms):
                groups.add(NutritionGroup.VERDURAS)

            for term, source in self.catalog.carb_sources:
                if normalized(term) in text:
                    groups.add(NutritionGroup.HIDRATOS)
                    carb_sources.add(source)

        return RecipeProfile(
            recipe=recipe,
            groups=frozenset(groups),
            protein_families=frozenset(families),
            carb_sources=frozenset(carb_sources),
        )

    def classify_many(self, recipes: list[CatalogRecipe]) -> list[RecipeProfile]:
        return [self.classify(recipe) for recipe in recipes]

    @staticmethod
    def _first_match(text: str, terms: tuple[str, ...]) -> str | None:
        for term in terms:
            if normalized(term) in text:
                return term
        return None
