"""Qt manual recipe workflows (real widgets, real SQLite, no service mocks)."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QDialog,QMessageBox
from PySide6.QtCore import Qt
from app.manual_recipe_ui import ManualRecipeDialog
from app.import_review_ui import RecipeReviewDialog
from app.models import MealType
import test_ui

class ManualRecipeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc08'])
    def setUp(self):
        self.tmp,self.window=test_ui.Block02UiTests().build_window();self.window.show();self.app.processEvents()
    def tearDown(self):
        self.window.close();self.window.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def fill(self,d,name='Receta manual'):
        d.name.setText(name);d.kind.setCurrentIndex(1)
        for c,v in enumerate(('Pollo','250','g')):d.table.item(0,c).setText(v)
        d.add_button.click()
        for c,v in enumerate(('Guarnición','opcional','')):d.table.item(1,c).setText(v)
        d.preparation.setPlainText('Paso uno');d.preparation.edit.selectAll();d.preparation.buttons['bold'].click();d.preparation.size.setCurrentText('18')
    def test_create_and_rich_editor(self):
        d=ManualRecipeDialog(self.window.library_page.library_service,self.window);d.show();self.app.processEvents()
        try:
            self.fill(d);self.assertTrue(d.preparation.size.isVisible());self.assertEqual(d.preparation.note().format,'html');self.assertIn('18pt',d.preparation.note().content)
            d.add_button.click();self.assertEqual(d.table.rowCount(),3);d.table.setCurrentCell(2,0);d.remove_button.click();self.assertEqual(d.table.rowCount(),2)
            d.save_button.click();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            recipe,ings=self.window.repository.get_recipe(d.recipe_id);self.assertIsNone(recipe['kcal']);self.assertEqual(ings[1]['unit_normalized'],'opcional');self.assertIn('18pt',self.window.repository.note_for(d.recipe_id).content)
        finally:d.hide();d.deleteLater()
    def test_validation_duplicate_and_cancel_keep_data(self):
        service=self.window.library_page.library_service;d=ManualRecipeDialog(service,self.window)
        try:
            with patch.object(QMessageBox,'warning') as warn:d.save_button.click();warn.assert_called_once()
            self.assertIsNone(d.recipe_id);self.fill(d);d.save_button.click();rid=d.recipe_id;self.assertIsNotNone(rid)
        finally:d.deleteLater()
        other=ManualRecipeDialog(service,self.window)
        try:
            self.fill(other)
            with patch.object(QMessageBox,'warning') as warn:other.save_button.click();warn.assert_called_once()
            self.assertIsNone(other.recipe_id);self.assertEqual(other.name.text(),'Receta manual');self.assertEqual(len(self.window.repository.list_recipes(MealType.COMIDA)),1)
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):other.reject()
            self.assertEqual(other.name.text(),'Receta manual')
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):other.reject()
            self.assertEqual(len(self.window.repository.list_recipes(MealType.COMIDA)),1)
        finally:other.deleteLater()
    def test_home_and_library_buttons_create_select_and_edit(self):
        w=self.window;lib=w.library_page
        def run_create(d):self.fill(d);d.save_button.click();return d.result()
        with patch.object(ManualRecipeDialog,'exec',run_create):w.home_page.manual_button.click()
        self.assertIs(w.stack.currentWidget(),lib);rid=lib.selected_recipe_id();self.assertIsNotNone(rid)
        self.assertEqual(lib.detail_title.text(),'Receta manual');self.assertTrue(lib.edit_button.isEnabled())
        def run_edit(d):
            d.name.setText('Receta editada');d.table.item(1,2).setText('al gusto');d.save_edit();return d.result()
        with patch.object(RecipeReviewDialog,'exec',run_edit):lib.edit_button.click()
        self.assertEqual(lib.selected_recipe_id(),rid);recipe,ings=w.repository.get_recipe(rid);self.assertEqual(recipe['name'],'Receta editada');self.assertEqual(ings[1]['unit_normalized'],'al gusto');self.assertIn('al gusto',ings[1]['raw_text']);self.assertNotIn('opcional',ings[1]['raw_text'])
        def second(d):self.fill(d,'Otra manual');d.kind.setCurrentIndex(3);d.save_button.click();return d.result()
        with patch.object(ManualRecipeDialog,'exec',second):lib.manual_button.click()
        self.assertEqual(lib.tabs.currentIndex(),2);self.assertEqual(lib.detail_title.text(),'Otra manual')
    def test_home_buttons_do_not_overlap_at_normal_sizes(self):
        w=self.window;w.show_home();h=w.home_page
        for width,height in ((1440,850),(1050,680),(1920,1080)):
            w.resize(width,height);self.app.processEvents()
            for button in (h.library_button,h.manual_button,h.exit_button):self.assertTrue(h.rect().contains(button.geometry()))
            self.assertFalse(h.manual_button.geometry().intersects(h.library_button.geometry()));self.assertFalse(h.manual_button.geometry().intersects(h.exit_button.geometry()))
