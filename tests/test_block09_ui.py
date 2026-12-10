"""Real Qt controls with bounded modal watchdog from validated BLOCK08."""
import os, unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QDialog
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from app.manual_recipe_ui import ManualRecipeDialog
from app.import_review_ui import RecipeReviewDialog,MealChoiceDialog
from app.models import MealType
from app.peer_sync_ui import PresencePanel
from app.recipe_extraction import reviewed_recipe
from test_block08_ui import ModalWatchdog
from test_block09 import draft, EMOJI, B, C, D
import test_ui

class SharedQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc09'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window();self.w.resize(1440,850);self.w.show();self.app.processEvents()
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def test_manual_clipboard_shared_library_and_edit(self):
        page=self.w.library_page;d=ManualRecipeDialog(page.library_service,self.w);d.show();d.activateWindow();self.app.processEvents()
        try:
            self.assertEqual([d.kind.itemText(i) for i in range(1,d.kind.count())],['COMIDA','CENA','COMIDA Y CENA','DULCES'])
            d.name.setFocus();self.app.clipboard().setText(EMOJI);QTest.keyClick(d.name,Qt.Key.Key_V,Qt.KeyboardModifier.ControlModifier);self.assertEqual(d.name.text(),EMOJI)
            d.kind.setCurrentIndex(d.kind.findText(B.value));d.kcal.setText('453')
            for i,text in enumerate(('Harina','100','g')):d.table.item(0,i).setText(text)
            d.save_button.click();self.assertEqual(d.result(),QDialog.DialogCode.Accepted);rid=d.recipe_id;self.assertIsNotNone(rid)
        finally:d.hide();d.deleteLater()
        self.w.show_library();page.refresh_library();self.app.processEvents();self.assertEqual(page.tabs.count(),3)
        self.assertEqual([page.tabs.tabText(i) for i in range(3)],['COMIDA (1)','CENA (1)','DULCES (0)'])
        for i,k in enumerate((C,D)):
            page.tabs.setCurrentIndex(i);page.tables[k].selectRow(0);self.app.processEvents();self.assertEqual(page.selected_recipe_id(),rid);self.assertEqual(page.detail_title.text(),EMOJI);self.assertEqual(page.detail_meta.text(),'COMIDA Y CENA · 453 kcal')
        edit=RecipeReviewDialog([page.library_service.draft_for(rid)],self.w,edit_mode=True);edit.show();self.app.processEvents()
        try:
            self.assertEqual(edit.kind.currentText(),B.value);edit.name.setText('Pizza 🍕');edit.save_edit();self.assertEqual(edit.result(),QDialog.DialogCode.Accepted);page.library_service.edit(rid,edit.approved_recipes[0])
        finally:edit.hide();edit.deleteLater()
        page.refresh_library();self.assertEqual(page.tables[C].item(0,0).text(),'Pizza 🍕');self.assertEqual(page.tables[D].item(0,0).text(),'Pizza 🍕')
    def test_review_multiple_categories_and_emoji(self):
        ds=[draft(k,f'🍕 Receta {i}') for i,k in enumerate((C,B,MealType.DULCES,D))]
        d=RecipeReviewDialog(ds,self.w);d.show();self.app.processEvents()
        try:
            for i,k in enumerate((C,B,MealType.DULCES,D)):
                self.assertEqual(d.index,i);d.kind.setCurrentIndex(d.kind.findText(k.value));d.approve_current()
            self.assertEqual(d.result(),QDialog.DialogCode.Accepted);self.assertEqual([r.meal_type for r in d.approved_recipes],[C,B,MealType.DULCES,D]);self.assertEqual(d.approved_recipes[1].name,'🍕 Receta 1')
        finally:d.hide();d.deleteLater()
    def test_import_default_shared_and_menu_postit(self):
        from PySide6.QtWidgets import QPushButton
        choice=MealChoiceDialog(self.w);choice.show();self.app.processEvents()
        try:
            labels=[b.text() for b in choice.findChildren(QPushButton)]
            self.assertIn(B.value,labels);next(b for b in choice.findChildren(QPushButton) if b.text()==B.value).click();self.assertEqual(choice.meal_type,B)
        finally:choice.hide();choice.deleteLater()
        lib=self.w.library_page.library_service;rid=lib.create(draft(B,EMOJI));lib.create(draft(C,'Solo comida'))
        from datetime import date
        p=self.w.planning_service.generate_and_persist(date(2027,1,1),42)
        self.w.show_period('weekly');self.app.processEvents()
        self.assertTrue(all(card.cena_label.text()==EMOJI for card in self.w.weekly_page.day_cards))

    def test_presence_long_names_geometry_and_full_tooltip(self):
        w=PresencePanel(self.w,lambda:None);w.show();self.app.processEvents()
        try:
            a='Javi 👨‍🍳';b='Alba 👩🏽‍🍳 ❤️ '+('😊'*12);w.render(True,a,b,True,False,'Sincronizado');self.app.processEvents()
            self.assertIn(a,w.button.toolTip());self.assertIn(b,w.button.toolTip());self.assertEqual(w.button.width(),154)
            for label,dot in zip(w.names,w.dots):self.assertFalse(label.geometry().intersects(dot.geometry()))
            self.assertIn('#56846a',w.dots[0].styleSheet());self.assertIn('#bd514a',w.dots[1].styleSheet())
        finally:w.hide();w.deleteLater()
