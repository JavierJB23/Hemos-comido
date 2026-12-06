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
    def test_square_buttons_icons_and_equal_size(self):
        d=SourceChoiceDialog(); self.assertEqual(d.pc_button.size(),d.mobile_button.size()); self.assertFalse(d.pc_button.icon().pixmap(48,48).isNull()); self.assertFalse(d.mobile_button.icon().pixmap(48,48).isNull()); d.show(); self.app.processEvents(); self.assertLess(d.pc_button.x(),d.mobile_button.x()); d.close(); d.deleteLater()
    def test_optional_kcal_and_preparation_review_navigation(self):
        drafts=[identify_recipe('Galletas\nIngredientes\nHarina: 200 g\nPreparación\nMezclar.','1',MealType.DULCES), identify_recipe('Arroz\nIngredientes\nArroz: 150 g','2',MealType.CENA)]
        d=RecipeReviewDialog(drafts); self.assertEqual(d.kind.currentText(),'DULCES'); self.assertFalse(d.preparation.isReadOnly()); self.assertTrue(d.raw.isReadOnly()); original=d.raw.toPlainText(); d.preparation.setPlainText('Mi preparación'); d.kcal.setText('-'); d.name.setText('Mi dulce'); d.approve_current(); d.navigate(1); d.discard_current(); d.navigate(-1); self.assertEqual(d.preparation.toPlainText(),'Mi preparación'); self.assertEqual(d.raw.toPlainText(),original); d.finish(); r=d.approved_recipes[0]; self.assertEqual(r.name,'Mi dulce'); self.assertIsNone(r.kcal); self.assertEqual(r.preparation,'Mi preparación'); d.deleteLater()
    def test_edit_mode_save_and_cancel(self):
        d=RecipeReviewDialog([identify_recipe('Sopa\nIngredientes\nPatata: 2 unidades','1',MealType.COMIDA)],edit_mode=True); d.name.setText('Nueva sopa'); d.preparation.setPlainText('Anotación'); d.save_edit(); self.assertEqual(d.approved_recipes[0].name,'Nueva sopa'); self.assertEqual(d.approved_recipes[0].preparation,'Anotación'); d.deleteLater()
        d=RecipeReviewDialog([identify_recipe('Sopa\nIngredientes\nPatata: 2 unidades','1',MealType.COMIDA)],edit_mode=True); d.name.setText('No guardar'); d.reject(); self.assertEqual(d.approved_recipes,[]); d.deleteLater()
    def test_closed_combo_ignores_wheel(self):
        from app.modern_controls import ModernComboBox
        from PySide6.QtCore import QPointF, QPoint, Qt
        from PySide6.QtGui import QWheelEvent
        combo=ModernComboBox(); combo.addItems(['No','Sí']); combo.setCurrentIndex(0)
        event=QWheelEvent(QPointF(5,5),QPointF(5,5),QPoint(),QPoint(0,-120),Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
        combo.wheelEvent(event); self.assertEqual(combo.currentIndex(),0); self.assertFalse(event.isAccepted()); combo.deleteLater()
