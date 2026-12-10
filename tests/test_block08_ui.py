"""Qt manual recipe workflows (real widgets, real SQLite, no service mocks)."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QDialog,QLineEdit,QPushButton,QAbstractItemView
from PySide6.QtTest import QTest
from PySide6.QtCore import QRect,QTimer
from app.dialogs import QMessageBox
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
        d.add_button.click();d.table.finish_edit()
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
    def test_library_button_creates_selects_and_edits(self):
        w=self.window;lib=w.library_page
        def run_create(d):self.fill(d);d.save_button.click();return d.result()
        self.assertFalse(hasattr(w.home_page,'manual_button'));w.home_page.library_button.click()
        self.assertTrue(lib.manual_button.isVisible())
        with patch.object(ManualRecipeDialog,'exec',run_create):lib.manual_button.click()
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
        controls=(h.weekly_button,h.biweekly_button,h.monthly_button,h.library_button,h.exit_button)
        self.assertEqual({b.text() for b in h.findChildren(QPushButton, options=Qt.FindChildOption.FindDirectChildrenOnly)},
                         {'SEMANAL','BISEMANAL','MENSUAL','HEMOS PENSADO','HEMOS ACABADO','HEMOS CONECTADO'})
        for width,height in ((1440,850),(1050,680),(1920,1080),(1280,720)):
            w.resize(width,height);self.app.processEvents()
            for i,control in enumerate(controls):
                self.assertTrue(h.rect().contains(control.geometry()))
                for other in controls[i+1:]:self.assertFalse(control.geometry().intersects(other.geometry()))
                self.assertFalse(control.geometry().intersects(h.sync_button.geometry()))
            scale=max(h.width()/1672,h.height()/941)
            x0=(h.width()-1672*scale)/2;y0=(h.height()-941*scale)/2
            for button,(x,y,sw,sh) in zip(controls[-2:],((358,641,395,138),(891,641,393,138))):
                outer=QRect(round(x0+x*scale),round(y0+y*scale),max(90,round(sw*scale)),max(60,round(sh*scale)))
                expected=QRect(0,0,min(outer.width()-24,max(210,int(outer.width()*.80))),min(outer.height()-22,max(70,int(outer.height()*.56))))
                expected.moveCenter(outer.center());self.assertEqual(button.geometry(),expected)

    def active_editor(self,table,row,column):
        self.app.processEvents()
        self.assertEqual((table.currentRow(),table.currentColumn()),(row,column))
        editor=table.indexWidget(table.currentIndex())
        self.assertIsInstance(editor,QLineEdit)
        self.assertIs(self.app.focusWidget(),editor)
        return editor

    def test_keyboard_entry_tab_add_and_save_active_cell(self):
        d=ManualRecipeDialog(self.window.library_page.library_service,self.window)
        d.show();d.activateWindow();self.app.processEvents()
        try:
            self.assertIs(self.app.focusWidget(),d.name)
            QTest.keyClicks(d.name,'Entrada teclado');d.kind.setCurrentIndex(1)
            QTest.mouseClick(d.add_button,Qt.MouseButton.LeftButton)
            editor=self.active_editor(d.table,1,0)
            QTest.keyClicks(editor,'Pechuga de pollo');self.assertEqual(editor.text(),'Pechuga de pollo')
            QTest.keyClick(editor,Qt.Key.Key_Tab)
            editor=self.active_editor(d.table,1,1);QTest.keyClicks(editor,'250')
            QTest.keyClick(editor,Qt.Key.Key_Tab)
            editor=self.active_editor(d.table,1,2);QTest.keyClicks(editor,'g')
            QTest.keyClick(editor,Qt.Key.Key_Backtab)
            editor=self.active_editor(d.table,1,1);self.assertEqual(editor.text(),'250')
            QTest.keyClick(editor,Qt.Key.Key_Tab);editor=self.active_editor(d.table,1,2)
            self.assertEqual(editor.text(),'g')
            # Programmatic click exercises the commit path even without a focus transfer.
            d.add_button.click();editor=self.active_editor(d.table,2,0)
            self.assertEqual([d.table.item(1,c).text() for c in range(3)],['Pechuga de pollo','250','g'])
            QTest.keyClicks(editor,'Sal');self.assertEqual(editor.text(),'Sal')
            d.save_button.click();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            _,ings=self.window.repository.get_recipe(d.recipe_id)
            self.assertEqual(len(ings),2);self.assertEqual(ings[0]['quantity_value'],'250');self.assertEqual(ings[1]['name'],'Sal')
        finally:d.hide();d.deleteLater()

    def test_edit_mode_add_ingredient_keyboard(self):
        from test_block08 import draft
        d=RecipeReviewDialog([draft()],self.window,edit_mode=True);d.show();d.activateWindow();self.app.processEvents()
        try:
            count=d.table.rowCount();button=next(b for b in d.findChildren(QPushButton) if b.text()=='+ Ingrediente')
            QTest.mouseClick(button,Qt.MouseButton.LeftButton);editor=self.active_editor(d.table,count,0)
            QTest.keyClicks(editor,'Pimienta');d.save_edit();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            self.assertEqual(d.drafts[0].ingredients[-1].name,'Pimienta')
        finally:d.hide();d.deleteLater()

    def test_real_spanish_confirmation_and_safe_dismissal(self):
        d=ManualRecipeDialog(self.window.library_page.library_service,self.window);d.show();d.name.setText('Borrador');self.app.processEvents()
        B=QMessageBox.StandardButton
        def drive(action,expected):
            errors=[]
            def interact():
                box=QApplication.activeModalWidget()
                try:
                    self.assertIsInstance(box,QMessageBox)
                    self.assertEqual(box.button(B.Yes).text(),'Sí');self.assertEqual(box.button(B.No).text(),'No')
                    self.assertIs(box.defaultButton(),box.button(B.No));action(box)
                except BaseException as e:
                    errors.append(e)
                    if isinstance(box,QMessageBox):box.done(B.No.value)
            QTimer.singleShot(0,interact);d.reject()
            if errors:raise errors[0]
            self.assertEqual(d.isVisible(),expected);self.assertIsNone(d.recipe_id)
            self.assertEqual(len(self.window.repository.list_recipes(MealType.COMIDA)),0)
        try:
            drive(lambda b:b.button(B.No).click(),True)
            drive(lambda b:QTest.keyClick(b,Qt.Key.Key_Escape),True)
            drive(lambda b:b.close(),True)
            drive(lambda b:b.button(B.Yes).click(),False)
        finally:d.hide();d.deleteLater()

    def test_real_localized_information_and_text_input(self):
        from app.dialogs import QInputDialog
        B=QMessageBox.StandardButton;errors=[]
        def info():
            box=QApplication.activeModalWidget()
            try:self.assertEqual(box.button(B.Ok).text(),'Aceptar')
            except BaseException as e:errors.append(e)
            finally:box.button(B.Ok).click()
        QTimer.singleShot(0,info);self.assertEqual(QMessageBox.information(self.window,'Aviso','Texto'),B.Ok)
        def input_dialog():
            box=QApplication.activeModalWidget()
            try:
                self.assertEqual(box.okButtonText(),'Aceptar');self.assertEqual(box.cancelButtonText(),'Cancelar')
            except BaseException as e:errors.append(e)
            finally:box.reject()
        QTimer.singleShot(0,input_dialog);self.assertEqual(QInputDialog.getText(self.window,'Nombre','Nombre:'),('',False))
        if errors:raise errors[0]
