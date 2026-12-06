import os
import unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from app.import_review_ui import SourceChoiceDialog, RecipeReviewDialog
from app.recipe_extraction import identify_recipe
from app.models import MealType

class ImportReviewUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication(['hc04-test'])
    def test_source_choice(self):
        d=SourceChoiceDialog(); self.assertEqual(d.pc_button.text(),'CARGAR DESDE PC'); self.assertFalse(d.mobile_button.isEnabled()); d.pc_button.click(); self.assertEqual(d.source,'pc'); d.deleteLater()
    def test_review_approval_and_navigation(self):
        drafts=[identify_recipe('Sopa\n450 kcal\nIngredientes\nPatata: 2 unidades','1',MealType.COMIDA), identify_recipe('Arroz\n420 kcal\nIngredientes\nArroz: 150 g','2',MealType.CENA)]
        d=RecipeReviewDialog(drafts); d.table.item(0,1).setText('3'); d.kind.setCurrentIndex(2); d.approve_current(); self.assertEqual(d.states[0],'Aprobada'); d.navigate(1); d.discard_current(); d.navigate(-1); self.assertEqual(d.table.item(0,1).text(),'3'); d.finish(); self.assertEqual(len(d.approved_recipes),1); self.assertEqual(d.approved_recipes[0].meal_type,MealType.CENA); d.deleteLater()
