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
        d=SourceChoiceDialog(); self.assertEqual(d.pc_button.text(),'CARGAR DESDE PC'); self.assertTrue(d.mobile_button.isEnabled()); d.pc_button.click(); self.assertEqual(d.source,'pc'); d.deleteLater()
    def test_review_approval_and_navigation(self):
        drafts=[identify_recipe('Sopa\n450 kcal\nIngredientes\nPatata: 2 unidades','1',MealType.COMIDA), identify_recipe('Arroz\n420 kcal\nIngredientes\nArroz: 150 g','2',MealType.CENA)]
        d=RecipeReviewDialog(drafts); d.table.item(0,1).setText('3'); d.kind.setCurrentIndex(2); d.approve_current(); self.assertEqual(d.states[0],'Aprobada'); self.assertEqual(d.index,1); d.navigate(-1); self.assertEqual(d.table.item(0,1).text(),'3'); d.navigate(1); d.discard_current(); self.assertEqual(d.result(),1); self.assertEqual(len(d.approved_recipes),1); self.assertEqual(d.approved_recipes[0].meal_type,MealType.CENA); d.deleteLater()
    def test_square_buttons_icons_and_equal_size(self):
        d=SourceChoiceDialog(); self.assertEqual(d.pc_button.size(),d.mobile_button.size()); self.assertFalse(d.pc_button.icon().pixmap(48,48).isNull()); self.assertFalse(d.mobile_button.icon().pixmap(48,48).isNull()); d.show(); self.app.processEvents(); self.assertLess(d.pc_button.x(),d.mobile_button.x()); d.close(); d.deleteLater()
    def test_optional_kcal_and_preparation_review_navigation(self):
        drafts=[identify_recipe('Galletas\nIngredientes\nHarina: 200 g\nPreparación\nMezclar.','1',MealType.DULCES), identify_recipe('Arroz\nIngredientes\nArroz: 150 g','2',MealType.CENA)]
        d=RecipeReviewDialog(drafts); self.assertEqual(d.kind.currentText(),'DULCES'); self.assertFalse(d.preparation.isReadOnly()); self.assertTrue(d.raw.isReadOnly()); original=d.raw.toPlainText(); d.preparation.setPlainText('Mi preparación'); d.kcal.setText('-'); d.name.setText('Mi dulce'); d.approve_current(); self.assertEqual(d.index,1); d.navigate(-1); self.assertEqual(d.preparation.toPlainText(),'Mi preparación'); self.assertEqual(d.raw.toPlainText(),original); d.navigate(1); d.discard_current(); self.assertEqual(d.result(),1); r=d.approved_recipes[0]; self.assertEqual(r.name,'Mi dulce'); self.assertIsNone(r.kcal); self.assertEqual(r.preparation,'Mi preparación'); d.deleteLater()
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

    def drafts(self, count=3):
        return [identify_recipe(f'Sopa {i}\nIngredientes\nPatata: 2 unidades',f'{i}.txt',MealType.COMIDA) for i in range(count)]

    def test_single_approval_finishes_without_continue_button(self):
        from PySide6.QtWidgets import QPushButton, QDialog
        d=RecipeReviewDialog(self.drafts(1))
        try:
            self.assertFalse(any('continuar con aprobadas' in b.text().casefold() for b in d.findChildren(QPushButton)))
            d.approve.click(); self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            self.assertEqual(len(d.approved_recipes),1)
        finally: d.deleteLater()

    def test_discard_invalid_advances_and_finishes_all_discarded(self):
        from PySide6.QtWidgets import QDialog
        drafts=self.drafts(2); drafts[0].name=''; drafts[1].ingredients=[]
        d=RecipeReviewDialog(drafts)
        try:
            d.discard.click(); self.assertEqual(d.index,1); self.assertEqual(d.states[0],'Descartada')
            d.discard.click(); self.assertEqual(d.result(),QDialog.DialogCode.Accepted); self.assertEqual(d.approved_recipes,[])
        finally: d.deleteLater()

    def test_invalid_approval_stays_here(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QMessageBox
        d=RecipeReviewDialog(self.drafts())
        try:
            d.name.clear()
            with patch.object(QMessageBox,'warning') as warning: d.approve.click()
            warning.assert_called_once(); self.assertEqual(d.index,0); self.assertEqual(d.states[0],'Pendiente')
        finally: d.deleteLater()

    def test_rectify_approved_and_discarded_then_wrap_to_pending(self):
        d=RecipeReviewDialog(self.drafts(4))
        try:
            d.approve.click(); self.assertEqual(d.index,1)
            d.discard.click(); self.assertEqual(d.index,2)
            d.navigate(-1); d.approve.click(); self.assertEqual(d.index,2)
            d.navigate(-1); d.navigate(-1); self.assertEqual(d.index,0)
            d.name.setText('Sopa corregida'); self.assertEqual(d.states[0],'Pendiente')
            d.navigate(1); d.navigate(1); d.navigate(1); self.assertEqual(d.index,3)
            d.approve.click(); self.assertEqual(d.index,0)
            d.approve.click(); self.assertEqual(d.index,2)
            d.discard.click(); self.assertEqual(d.states,['Aprobada','Aprobada','Descartada','Aprobada'])
            self.assertEqual([r.name for r in d.approved_recipes],['Sopa corregida','Sopa 1','Sopa 3'])
        finally: d.deleteLater()

    def test_cancel_discards_provisional_approvals(self):
        d=RecipeReviewDialog(self.drafts(2))
        try:
            d.approve.click(); self.assertEqual(d.index,1); self.assertIn('Aprobadas: 1',d.state.text()); self.assertIn('Pendientes: 1',d.state.text())
            d.reject(); self.assertEqual(d.approved_recipes,[])
        finally: d.deleteLater()

    def test_rich_draft_navigation_and_approval_invalidation(self):
        drafts=[identify_recipe('Sopa\nIngredientes\nPatata: 2 unidades','1',MealType.COMIDA),identify_recipe('Arroz\nIngredientes\nArroz: 150 g','2',MealType.CENA)]
        d=RecipeReviewDialog(drafts)
        try:
            raw=d.raw.toPlainText(); d.preparation.setPlainText('Paso uno'); d.preparation.edit.selectAll(); d.preparation.buttons['bold'].click(); d.approve_current(); self.assertEqual(d.index,1); d.navigate(-1); self.assertEqual(d.preparation.toPlainText(),'Paso uno'); self.assertEqual(d.preparation.note().format,'html'); self.assertEqual(d.raw.toPlainText(),raw); d.preparation.edit.selectAll(); d.preparation.buttons['italic'].click(); self.assertEqual(d.states[0],'Pendiente'); d.approve_current(); self.assertEqual(d.index,1); d.discard_current(); self.assertEqual(d.result(),1); self.assertEqual(len(d.approved_recipes),1); self.assertEqual(d.approved_recipes[0].preparation_format,'html'); self.assertIn('font-style:italic',d.approved_recipes[0].preparation)
        finally: d.deleteLater(); self.app.processEvents()
