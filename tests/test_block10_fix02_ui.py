"""Production Qt unit editors, keyboard/mouse actions, real persistence."""
import os, unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QDialog,QLineEdit,QStyle,QStyleOptionComboBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from app.ingredient_table import UnitCombo
from app.manual_recipe_ui import ManualRecipeDialog
from app.import_review_ui import RecipeReviewDialog
from app.recipe_extraction import RecipeDraft,IngredientDraft,_ingredient
from app.models import MealType
from app.recipe_library_service import RecipeLibraryService
from test_block08_ui import ModalWatchdog
import test_ui

class Fix02UnitUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc10fix02'])
    def setUp(self):
        self.tmp,self.window=test_ui.Block02UiTests().build_window();self.window.show();self.app.processEvents()
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close);self.lib=RecipeLibraryService(self.window.repository)
    def tearDown(self):
        self.window.close();self.window.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def show(self,d):
        d.show();d.activateWindow();self.app.processEvents();self.addCleanup(self.cleanup_dialog,d);return d
    def cleanup_dialog(self,d):d.hide();d.deleteLater();self.app.processEvents()
    def editor(self,d,r,c):
        d.table.finish_edit();d.table.setCurrentCell(r,c);d.table.editItem(d.table.item(r,c));self.app.processEvents()
        widget=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(widget,UnitCombo if c==2 else QLineEdit);return widget
    def type_unit(self,combo,text):
        edit=combo.lineEdit();QTest.keyClick(edit,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(edit,text);self.app.processEvents();return edit
    def manual(self,name='Receta FIX02'):
        d=self.show(ManualRecipeDialog(self.lib,self.window));self.assertIs(self.app.focusWidget(),d.name)
        QTest.keyClicks(d.name,name);d.kind.setCurrentIndex(1)
        for c,v in enumerate(('Ternera','2','')):d.table.item(0,c).setText(v)
        return d
    def test_completion_and_save_active_unit(self):
        d=self.manual();combo=self.editor(d,0,2);edit=self.type_unit(combo,'file');completer=combo.unit_completer
        self.assertTrue(completer.popup().isVisible());model=completer.popup().model();matches=[model.index(i,0).data() for i in range(model.rowCount())];self.assertIn('filete',matches)
        idx=model.index(matches.index('filete'),0);completer.popup().scrollTo(idx);QTest.mouseClick(completer.popup().viewport(),Qt.MouseButton.LeftButton,pos=completer.popup().visualRect(idx).center());self.app.processEvents()
        # Explicit completion, not a programmatic setCurrentIndex.
        self.assertEqual(d.table.draft_row(0,live=True).unit,'filete');QTest.qWait(100);self.assertIn('300 g',d.table.preview_label.text())
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        row=self.window.repository.get_recipe(d.recipe_id)[1][0];self.assertEqual((row['quantity_value'],row['unit_raw']),('2','filete'))
    def test_custom_active_and_dynamic_rows(self):
        d=self.manual('Medidas propias');combo=self.editor(d,0,2);self.type_unit(combo,'montoncitos')
        d.add_button.click();self.app.processEvents();self.assertEqual(d.table.item(0,2).text(),'montoncitos')
        name=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(name,QLineEdit);QTest.keyClicks(name,'Arroz');QTest.keyClick(name,Qt.Key.Key_Tab);self.app.processEvents()
        amount=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(amount,QLineEdit);QTest.keyClicks(amount,'0,5');QTest.keyClick(amount,Qt.Key.Key_Tab);self.app.processEvents()
        combo=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(combo,UnitCombo);self.type_unit(combo,'kg');d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        rows=self.window.repository.get_recipe(d.recipe_id)[1];self.assertEqual([(r['name'],r['quantity_value'],r['unit_raw']) for r in rows],[('Ternera','2','montoncitos'),('Arroz','0.5','kg')])
    def test_popup_escape_mouse_and_keyboard(self):
        d=self.manual('Popup');combo=self.editor(d,0,2);opt=QStyleOptionComboBox();combo.initStyleOption(opt)
        arrow=combo.style().subControlRect(QStyle.ComplexControl.CC_ComboBox,opt,QStyle.SubControl.SC_ComboBoxArrow,combo)
        QTest.mouseClick(combo,Qt.MouseButton.LeftButton,pos=arrow.center());self.app.processEvents();self.assertTrue(combo.view().isVisible())
        QTest.keyClick(combo.view(),Qt.Key.Key_Escape);self.app.processEvents();self.assertFalse(combo.view().isVisible());self.assertTrue(d.isVisible())
        QTest.keyClick(combo,Qt.Key.Key_F4);self.app.processEvents();self.assertTrue(combo.view().isVisible());QTest.keyClick(combo.view(),Qt.Key.Key_Escape);self.app.processEvents();self.assertTrue(d.isVisible())
        if d.table.active_editor is not combo:combo=self.editor(d,0,2)
        self.type_unit(combo,'kg');d.table.finish_edit();self.assertEqual(d.table.item(0,2).text(),'kg')
        # Recompute after changing ingredient and quantity without changing unit.
        d.table.item(0,0).setText('Salmón');d.table.item(0,1).setText('0,5');QTest.qWait(100);self.assertIn('500 g',d.table.preview_label.text());self.assertEqual(d.table.item(0,2).text(),'kg')
        combo=self.editor(d,0,2);self.assertGreaterEqual(combo.findText('lomo'),0);self.assertEqual(combo.currentText(),'kg')
    def test_edit_preserves_raw_then_invalidates_changed_row(self):
        rid=self.lib.create(RecipeDraft('manual','Pollo explícito','',MealType.COMIDA,[_ingredient('2 filetes de pollo (300 g en total)'),IngredientDraft('XYZ','2','montoncitos')]))
        before=self.window.repository.get_recipe(rid)[1];d=self.show(RecipeReviewDialog([self.lib.draft_for(rid)],self.window,edit_mode=True));self.assertEqual(d.table.columnCount(),3)
        combo=self.editor(d,1,2);self.assertEqual(combo.currentText(),'montoncitos');d.table.finish_edit();d.preparation.setPlainText('Nueva preparación');d.approve.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted);self.lib.edit(rid,d.approved_recipes[0]);self.assertEqual(self.window.repository.get_recipe(rid)[1],before)
        e=self.show(RecipeReviewDialog([self.lib.draft_for(rid)],self.window,edit_mode=True));amount=self.editor(e,0,1);QTest.keyClick(amount,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(amount,'3');e.approve.click();self.guard.assert_clean();self.assertEqual(e.result(),QDialog.DialogCode.Accepted);self.lib.edit(rid,e.approved_recipes[0]);rows=self.window.repository.get_recipe(rid)[1];self.assertNotIn('300 g',rows[0]['raw_text']);self.assertEqual(rows[1],before[1]);self.assertEqual(rows[0]['quantity_value'],'3')
    def test_import_navigation_and_qualitative(self):
        drafts=[RecipeDraft('PC',n,'',MealType.COMIDA,[IngredientDraft('Harina','2','cda','Harina: 2 cda')]) for n in ('Uno','Dos')]
        d=self.show(RecipeReviewDialog(drafts,self.window));combo=self.editor(d,0,2);self.type_unit(combo,'cucharadita');d.next.click();self.assertEqual(d.index,1);self.assertEqual(drafts[0].ingredients[0].unit,'cucharadita');self.assertEqual(drafts[0].ingredients[0].raw,'')
        d.previous.click();self.assertEqual(d.table.item(0,2).text(),'cucharadita');d.approve.click();self.assertEqual(d.index,1);d.discard.click();self.guard.assert_clean();self.assertEqual(len(d.approved_recipes),1);self.assertEqual(d.approved_recipes[0].ingredients[0].unit_raw,'cucharadita')
        m=self.manual('Al gusto');m.table.item(0,1).setText('');combo=self.editor(m,0,2);self.type_unit(combo,'al gusto');m.save_button.click();self.guard.assert_clean();self.assertEqual(m.result(),QDialog.DialogCode.Accepted);row=self.window.repository.get_recipe(m.recipe_id)[1][0];self.assertIsNone(row['quantity_value']);self.assertEqual(row['unit_raw'],'al gusto')
