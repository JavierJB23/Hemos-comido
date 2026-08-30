from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT))

from app.import_service import ImportService
from app.models import MealType
from app.repository import RecipeRepository

FIXTURE = ROOT / "TEST_DATA" / "recetas_aprobadas.xlsx"


def silent_logger():
    logger = logging.getLogger("test_hemos")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.DEBUG)
    return logger


def modify_kcal(source: Path, dest: Path, old_value="495", new_value="496"):
    shutil.copy2(source, dest)
    tmp = dest.with_suffix(".tmp")
    with ZipFile(dest, "r") as zin, ZipFile(tmp, "w", ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                root = ET.fromstring(data)
                ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
                for c in root.findall(f".//{{{ns}}}c"):
                    if c.attrib.get("r") == "F5":
                        v = c.find(f"{{{ns}}}v")
                        v.text = new_value
                        break
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            zout.writestr(item, data)
    tmp.replace(dest)


class Block01Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "hemos.sqlite3"
        self.logger = silent_logger()
        self.repo = RecipeRepository(self.db, self.logger)
        self.service = ImportService(self.repo, self.logger)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_real_excel_counts_and_parser(self):
        plan = self.service.analyze(str(FIXTURE))
        self.assertFalse(plan.has_errors, [i.message for i in plan.issues])
        self.assertEqual(plan.detected_counts[MealType.COMIDA], 11)
        self.assertEqual(plan.detected_counts[MealType.CENA], 10)
        self.assertEqual(len(plan.recipes), 21)
        self.assertEqual(sum(len(r.ingredients) for r in plan.recipes), 91)
        by_name = {(r.meal_type.value, r.name): r for r in plan.recipes}
        gazpacho = by_name[("CENA", "Gazpacho con revuelto de calabacín")]
        claras = next(i for i in gazpacho.ingredients if i.name == "Claras de huevo")
        self.assertEqual(str(claras.quantity), "360")
        sopa = by_name[("CENA", "Sopa de pollo con fideos de repollo")]
        cebolla = next(i for i in sopa.ingredients if i.name == "Cebolla")
        self.assertEqual(str(cebolla.quantity), "1.5")
        sepia = by_name[("COMIDA", "Sepia al vapor con edamame y vinagreta ligera de cilantro")]
        agua = next(i for i in sepia.ingredients if i.name == "Agua")
        self.assertEqual(str(agua.quantity), "500")
        sandwich = by_name[("CENA", "Sándwich crujiente de sardina asada y pimiento ahumado")]
        pimiento = next(i for i in sandwich.ingredients if i.name.startswith("Pimiento"))
        self.assertEqual(pimiento.name, "Pimiento (rojo, amarillo o verde)")
        ensalada = by_name[("CENA", "Ensalada de alubias con queso y revuelto de judías verdes")]
        queso = next(i for i in ensalada.ingredients if i.name.startswith("Queso fresco"))
        self.assertEqual(queso.name, "Queso fresco burgos 0%")
        self.assertEqual(str(queso.quantity), "120")

    def test_b_first_import_then_exact_reimport(self):
        first = self.service.analyze(str(FIXTURE))
        self.assertEqual((len(first.new_recipes), len(first.unchanged_recipes), len(first.updated_recipes)), (21, 0, 0))
        self.service.apply(first)
        second = self.service.analyze(str(FIXTURE))
        self.assertEqual((len(second.new_recipes), len(second.unchanged_recipes), len(second.updated_recipes)), (0, 21, 0))
        self.assertEqual(len(self.repo.list_recipes(MealType.COMIDA)), 11)
        self.assertEqual(len(self.repo.list_recipes(MealType.CENA)), 10)

    def test_c_same_name_comida_cena_are_independent(self):
        plan = self.service.analyze(str(FIXTURE))
        self.service.apply(plan)
        with closing(sqlite3.connect(self.db)) as conn:
            rows = conn.execute("SELECT meal_type,kcal FROM recipes WHERE name=? ORDER BY meal_type", ("Merluza con garbanzos y tomate asado",)).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r[0] for r in rows}, {"COMIDA", "CENA"})
        self.assertEqual({int(r[1]) for r in rows}, {476, 378})

    def test_d_changed_recipe_is_update(self):
        first = self.service.analyze(str(FIXTURE))
        self.service.apply(first)
        changed = Path(self.tmp.name) / "changed.xlsx"
        modify_kcal(FIXTURE, changed)
        plan = self.service.analyze(str(changed))
        self.assertEqual((len(plan.new_recipes), len(plan.unchanged_recipes), len(plan.updated_recipes)), (0, 20, 1))
        self.assertEqual(plan.updated_recipes[0].name, "Revuelto de garbanzos con queso")
        self.service.apply(plan)
        with closing(sqlite3.connect(self.db)) as conn:
            kcal = conn.execute("SELECT kcal FROM recipes WHERE meal_type='COMIDA' AND name=?", ("Revuelto de garbanzos con queso",)).fetchone()[0]
        self.assertEqual(int(kcal), 496)

    def test_e_analysis_without_apply_does_not_change_db(self):
        first = self.service.analyze(str(FIXTURE))
        self.service.apply(first)
        changed = Path(self.tmp.name) / "changed.xlsx"
        modify_kcal(FIXTURE, changed, new_value="499")
        plan = self.service.analyze(str(changed))
        self.assertEqual(len(plan.updated_recipes), 1)
        with closing(sqlite3.connect(self.db)) as conn:
            kcal = conn.execute("SELECT kcal FROM recipes WHERE meal_type='COMIDA' AND name=?", ("Revuelto de garbanzos con queso",)).fetchone()[0]
        self.assertEqual(int(kcal), 495)


if __name__ == "__main__":
    unittest.main(verbosity=2)
