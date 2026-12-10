from __future__ import annotations

import hashlib
import json
import logging
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .ingredient_parser import canonical_text, decimal_text, parse_ingredient
from .models import ImportAnalysis, ImportIssue, MealType, Recipe
from .unicode_names import valid_name
from .repository import RecipeRepository
from .xlsx_reader import SheetData, read_xlsx

HEADERS = {"receta", "ingredientes", "kcal"}


class ImportService:
    def __init__(self, repository: RecipeRepository, logger: logging.Logger):
        self.repository = repository
        self.logger = logger

    def analyze(self, source_path: str) -> ImportAnalysis:
        source_path = str(Path(source_path))
        self.logger.info("Excel seleccionado: %s", source_path)
        analysis = ImportAnalysis(source_path=source_path)
        try:
            sheets = read_xlsx(source_path)
        except Exception as exc:
            issue = ImportIssue("ERROR", None, None, None, f"No se pudo leer el XLSX: {exc}")
            analysis.issues.append(issue)
            self.logger.error("Error de validación: %s", issue.message)
            return analysis

        blocks = self._locate_blocks(sheets, analysis)
        for meal_type in MealType:
            block = blocks.get(meal_type)
            if block is None:
                continue
            sheet, header_row, cols = block
            self._read_block(analysis, meal_type, sheet, header_row, cols)

        self.logger.info("COMIDAS detectadas: %d", analysis.detected_counts[MealType.COMIDA])
        self.logger.info("CENAS detectadas: %d", analysis.detected_counts[MealType.CENA])

        if not analysis.has_errors:
            # Cross-category or decorative matches in the same selection need review.
            self.check_selection(analysis, analysis.recipes)
            for recipe in analysis.recipes:
                try:
                    incoming = recipe
                    recipe = self.repository.import_target(recipe)
                    if (incoming.meal_type,incoming.name)!=(recipe.meal_type,recipe.name):
                        analysis.issues.append(ImportIssue("WARNING",recipe.meal_type,None,incoming.name, f"Coincidencia: se conserva «{recipe.name}» ({recipe.meal_type.value}). Para cambiar categoría o nombre, usa HEMOS EDITADO."))
                except ValueError as exc:
                    analysis.issues.append(ImportIssue("ERROR",recipe.meal_type,None,recipe.name,str(exc)))
                    continue
                existing = self.repository.fingerprint_for(recipe.meal_type, recipe.name_key)
                if existing is None:
                    analysis.new_recipes.append(recipe)
                elif existing == recipe.fingerprint:
                    analysis.unchanged_recipes.append(recipe)
                else:
                    analysis.updated_recipes.append(recipe)

        self.logger.info("Recetas nuevas: %d", len(analysis.new_recipes))
        self.logger.info("Recetas sin cambios: %d", len(analysis.unchanged_recipes))
        self.logger.info("Recetas actualizadas: %d", len(analysis.updated_recipes))
        self.logger.info("Errores de validación/parseo: %d", sum(i.level == "ERROR" for i in analysis.issues))
        return analysis

    @staticmethod
    def check_selection(analysis, recipes):
        from .unicode_names import decorative_key
        from .models import overlaps
        groups={}
        for recipe in recipes:
            groups.setdefault(decorative_key(recipe.name_key), []).append(recipe)
        for group in groups.values():
            for i,a in enumerate(group):
                for b in group[i+1:]:
                    if (a.meal_type,a.name_key)==(b.meal_type,b.name_key):
                        continue # existing exact duplicate handling
                    if overlaps(a.meal_type,b.meal_type):
                        analysis.issues.append(ImportIssue("ERROR",b.meal_type,None,b.name,"Posibles duplicados de categorías compatibles en la selección. Revisa y conserva una sola versión."))
                    elif {a.meal_type,b.meal_type}=={MealType.COMIDA,MealType.CENA}:
                        analysis.issues.append(ImportIssue("WARNING",b.meal_type,None,b.name,"Nombre similar en COMIDA y CENA. Se mantienen independientes; revisa antes de confirmar. Si son la misma receta, elige COMIDA Y CENA en una sola entrada."))

    def apply(self, analysis: ImportAnalysis) -> None:
        if analysis.has_errors:
            raise ValueError("No se puede aplicar una importación con errores")
        self.repository.apply_import(analysis.new_recipes, analysis.updated_recipes)

    def _locate_blocks(self, sheets: list[SheetData], analysis: ImportAnalysis):
        found: dict[MealType, tuple[SheetData, int, dict[str, int]]] = {}
        for meal_type in MealType:
            anchors: list[tuple[SheetData, int, int]] = []
            for sheet in sheets:
                for (row, col), value in sheet.cells.items():
                    if canonical_text(str(value)) == meal_type.value.casefold():
                        anchors.append((sheet, row, col))
            candidates = []
            for sheet, row, col in anchors:
                block = self._headers_below(sheet, row, col)
                if block:
                    candidates.append((sheet, *block))
            if meal_type in (MealType.DULCES,MealType.SHARED) and not candidates and not anchors:
                continue
            if len(candidates) != 1:
                msg = f"Se esperaba un bloque {meal_type.value} y se encontraron {len(candidates)}"
                analysis.issues.append(ImportIssue("ERROR", meal_type, None, None, msg))
                self.logger.error("Error de validación: %s", msg)
            else:
                found[meal_type] = candidates[0]
        return found

    @staticmethod
    def _headers_below(sheet: SheetData, anchor_row: int, anchor_col: int):
        for row in range(anchor_row + 1, min(anchor_row + 6, sheet.max_row + 1)):
            cols: dict[str, int] = {}
            for col in range(anchor_col, min(sheet.max_col, anchor_col + 2) + 1):
                value = canonical_text(str(sheet.cells.get((row, col), "")))
                if value in HEADERS:
                    cols[value] = col
            if HEADERS.issubset(cols):
                return row, cols
        return None

    def _read_block(self, analysis: ImportAnalysis, meal_type: MealType, sheet: SheetData, header_row: int, cols: dict[str, int]) -> None:
        seen_keys: set[str] = set()
        for row in range(header_row + 1, sheet.max_row + 1):
            name_raw = str(sheet.cells.get((row, cols["receta"]), "")).strip()
            ingredients_raw = str(sheet.cells.get((row, cols["ingredientes"]), "")).strip()
            kcal_raw = str(sheet.cells.get((row, cols["kcal"]), "")).strip()
            if name_raw.casefold() in {kind.value.casefold() for kind in MealType} and not ingredients_raw and not kcal_raw:
                break
            if not (name_raw or ingredients_raw or kcal_raw):
                continue
            if name_raw:
                analysis.detected_counts[meal_type] += 1
            if not name_raw:
                self._issue(analysis, meal_type, row, None, "Fila con datos pero sin nombre de receta")
                continue
            name = " ".join(name_raw.split())
            if not valid_name(name):
                self._issue(analysis, meal_type, row, name, "Nombre de receta no válido")
                continue
            name_key = canonical_text(name)
            if name_key in seen_keys:
                self._issue(analysis, meal_type, row, name, "Nombre duplicado dentro del mismo bloque del Excel")
                continue
            seen_keys.add(name_key)
            if not ingredients_raw:
                self._issue(analysis, meal_type, row, name, "La receta no contiene ingredientes")
                continue
            try:
                kcal = None if kcal_raw in ("", "-") else Decimal(kcal_raw.replace(",", "."))
                if kcal is not None and (not kcal.is_finite() or kcal < 0 or kcal > Decimal("10000000")):
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                self._issue(analysis, meal_type, row, name, f"Kcal no válida: {kcal_raw}")
                continue

            ingredients = []
            parse_failed = False
            position = 0
            for line in ingredients_raw.splitlines():
                if not line.strip():
                    continue
                position += 1
                ingredient, error = parse_ingredient(line, position)
                ingredients.append(ingredient)
                if error:
                    parse_failed = True
                    self._issue(analysis, meal_type, row, name, error, parse_error=True)
            if not ingredients:
                self._issue(analysis, meal_type, row, name, "La receta no contiene líneas de ingredientes")
                continue
            if parse_failed:
                continue

            fingerprint = self._fingerprint(meal_type, name_key, kcal, ingredients)
            analysis.recipes.append(Recipe(meal_type, name, name_key, kcal, tuple(ingredients), fingerprint))

    def _issue(self, analysis, meal_type, row, recipe_name, message, parse_error=False):
        issue = ImportIssue("ERROR", meal_type, row, recipe_name, message)
        analysis.issues.append(issue)
        kind = "Error de parseo de ingrediente" if parse_error else "Error de validación"
        self.logger.error("%s | %s | fila %s | %s | %s", kind, meal_type.value, row, recipe_name or "-", message)

    @staticmethod
    def _fingerprint(meal_type, name_key, kcal, ingredients) -> str:
        payload = {
            "meal_type": meal_type.value,
            "name": name_key,
            "kcal": decimal_text(kcal),
            "ingredients": [
                {
                    "name": canonical_text(i.name),
                    "quantity": decimal_text(i.quantity),
                    "unit": i.unit_normalized,
                }
                for i in ingredients
            ],
        }
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()
