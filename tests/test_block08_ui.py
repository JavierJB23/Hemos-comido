"""Qt manual recipe workflows (real widgets, real SQLite, no service mocks)."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from unittest.mock import patch
from PySide6.QtWidgets import (QApplication,QDialog,QLineEdit,QPushButton,QAbstractItemView,
    QMessageBox as QtMessageBox,QInputDialog as QtInputDialog)
from PySide6.QtTest import QTest
from PySide6.QtCore import QRect,QTimer
from app.dialogs import QMessageBox
from PySide6.QtCore import Qt
from app.manual_recipe_ui import ManualRecipeDialog
from app.import_review_ui import RecipeReviewDialog
from app.models import MealType
import test_ui

class ModalWatchdog:
    """Test-only guard: nested Qt exec() loops still process this GUI timer.

    Unexpected modal dialogs are dismissed without approval and recorded as
    failures. Intentional dialogs are driven only after matching type/title.
    No exception is allowed to escape a Qt timer callback (Qt may merely log it).
    """
    def __init__(self):
        self.errors = []
        self.expected = None
        self.seen = False
        self.timer = QTimer()
        self.timer.setInterval(25)
        self.timer.timeout.connect(self.inspect)
        self.timer.start()

    @staticmethod
    def describe(box):
        detail = box.text() if isinstance(box, QtMessageBox) else (
            box.labelText() if isinstance(box, QtInputDialog) else '')
        if isinstance(box, QtMessageBox) and box.informativeText():
            detail += ' | ' + box.informativeText()
        return f'{type(box).__name__} {box.windowTitle()!r}: {detail}'

    @staticmethod
    def dismiss(box):
        if isinstance(box, QtMessageBox):
            B = QtMessageBox.StandardButton
            for safe in (B.Cancel, B.No, B.Close):
                if box.standardButtons() & safe:
                    box.done(safe.value)
                    return
            # No positive answer, including for an OK-only warning.
            box.done(B.NoButton.value)
        else:
            # Bypass a custom reject() that might open another confirmation.
            box.done(QDialog.DialogCode.Rejected.value)

    def inspect(self):
        box = QApplication.activeModalWidget()
        if box is None:
            # Some headless platform plugins may not report an active window.
            box = next((w for w in QApplication.topLevelWidgets()
                        if isinstance(w, QDialog) and w.isVisible() and w.isModal()), None)
        if not isinstance(box, QDialog):
            return
        try:
            self.inspect_dialog(box)
        except BaseException as exc:
            self.errors.append(f'Error del watchdog modal: {exc!r}')
            try:
                QDialog.done(box, QDialog.DialogCode.Rejected.value)
            except BaseException as close_exc:
                self.errors.append(f'No se pudo cerrar el diálogo: {close_exc!r}')

    def inspect_dialog(self, box):
        description = self.describe(box)
        expected = self.expected
        if expected is not None:
            cls, title, interact = expected
            self.expected = None
            if isinstance(box, cls) and box.windowTitle() == title:
                self.seen = True
                try:
                    interact(box)
                    if not box.isVisible():
                        return
                    self.errors.append(f'El diálogo esperado no se cerró: {description}')
                except BaseException as exc:
                    self.errors.append(f'Error al comprobar {description}: {exc!r}')
            else:
                self.errors.append(f'Diálogo modal inesperado (se esperaba {title!r}): {description}')
        else:
            self.errors.append(f'Diálogo modal inesperado: {description}')
        self.dismiss(box)

    def assert_clean(self):
        if self.errors:
            raise AssertionError('\n'.join(self.errors))

    def run(self, action, cls, title, interact):
        self.assert_clean()
        self.expected = (cls, title, interact)
        self.seen = False
        try:
            result = action()
        finally:
            self.expected = None
        self.assert_clean()
        if not self.seen:
            raise AssertionError(f'No apareció el diálogo esperado: {title!r}')
        return result

    def close(self):
        self.timer.stop()
        self.assert_clean()


class ManualRecipeUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc08'])
    def setUp(self):
        self.modal_watchdog = ModalWatchdog()
        self.addCleanup(self.modal_watchdog.close)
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
        def second(d):self.fill(d,'Otra manual');d.kind.setCurrentIndex(d.kind.findText('DULCES'));d.save_button.click();return d.result()
        with patch.object(ManualRecipeDialog,'exec',second):lib.manual_button.click()
        self.assertEqual(lib.tabs.currentIndex(),2);self.assertEqual(lib.detail_title.text(),'Otra manual')
    def test_home_buttons_do_not_overlap_at_normal_sizes(self):
        w=self.window;w.show_home();h=w.home_page
        controls=(h.weekly_button,h.biweekly_button,h.monthly_button,h.library_button,h.exit_button)
        self.assertEqual({b.text() for b in h.findChildren(QPushButton, options=Qt.FindChildOption.FindDirectChildrenOnly)},
                         {'SEMANAL','BISEMANAL','MENSUAL','HEMOS PENSADO','HEMOS ACABADO','HEMOS CONECTADO','❄  HEMOS CONGELADO'})
        for width,height in ((1440,850),(1050,680),(1920,1080),(1280,720)):
            w.resize(width,height);self.app.processEvents()
            for i,control in enumerate(controls):
                self.assertTrue(h.rect().contains(control.geometry()))
                for other in controls[i+1:]:self.assertFalse(control.geometry().intersects(other.geometry()))
                self.assertFalse(control.geometry().intersects(h.sync_button.geometry()))
            self.assertTrue(h.rect().contains(h.freezer_button.geometry()))
            self.assertFalse(any(h.freezer_button.geometry().intersects(control.geometry()) for control in controls))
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
        if column==2:
            from app.ingredient_table import UnitCombo
            self.assertIsInstance(editor,UnitCombo)
            self.assertIn(self.app.focusWidget(),(editor,editor.lineEdit()));return editor.lineEdit()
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
            d.save_button.click();self.modal_watchdog.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            _,ings=self.window.repository.get_recipe(d.recipe_id)
            self.assertEqual(len(ings),2);self.assertEqual(ings[0]['quantity_value'],'250');self.assertEqual(ings[1]['name'],'Sal')
        finally:d.hide();d.deleteLater()

    def test_edit_mode_add_ingredient_keyboard(self):
        from test_block08 import draft
        from app.recipe_extraction import reviewed_recipe
        service = self.window.library_page.library_service
        rid = service.create(draft())
        self.assertIsNotNone(rid)
        existing = service.draft_for(rid)
        self.assertTrue(existing.allow_unitless)
        self.assertTrue(existing.allow_unquantified)
        # Fail before entering Qt if the fixture ceases to be a valid library draft.
        reviewed_recipe(existing)
        d = RecipeReviewDialog([existing], self.window, edit_mode=True)
        d.show();d.activateWindow();self.app.processEvents()
        try:
            count=d.table.rowCount();button=next(b for b in d.findChildren(QPushButton) if b.text()=='+ Ingrediente')
            QTest.mouseClick(button,Qt.MouseButton.LeftButton);editor=self.active_editor(d.table,count,0)
            QTest.keyClicks(editor,'Pimienta');self.assertEqual(editor.text(),'Pimienta')
            d.save_edit()
            self.modal_watchdog.assert_clean()
            self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            self.assertEqual(d.drafts[0].ingredients[-1].name,'Pimienta')
            self.assertEqual(len(d.approved_recipes),1)
            # The library performs this same transaction after an accepted dialog.
            service.edit(rid,d.approved_recipes[0])
            _,rows=self.window.repository.get_recipe(rid)
            self.assertEqual(len(rows),count+1)
            self.assertEqual(rows[-1]['name'],'Pimienta')
            self.assertIsNone(rows[-1]['quantity_value'])
            self.assertIsNone(rows[-1]['unit_normalized'])
        finally:d.hide();d.deleteLater()

    def test_real_spanish_confirmation_and_safe_dismissal(self):
        d=ManualRecipeDialog(self.window.library_page.library_service,self.window);d.show();d.name.setText('Borrador');self.app.processEvents()
        B=QMessageBox.StandardButton
        def drive(action,expected):
            def interact(box):
                self.assertIsInstance(box,QMessageBox)
                self.assertEqual(box.text(),'¿Descartamos la receta sin guardar?')
                self.assertEqual(box.button(B.Yes).text(),'Sí');self.assertEqual(box.button(B.No).text(),'No')
                self.assertIs(box.defaultButton(),box.button(B.No));action(box)
            self.modal_watchdog.run(d.reject,QMessageBox,'HEMOS REDACTADO',interact)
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
        B=QMessageBox.StandardButton
        def info(box):
            self.assertEqual(box.text(),'Texto')
            self.assertEqual(box.button(B.Ok).text(),'Aceptar')
            box.button(B.Ok).click()
        self.assertEqual(self.modal_watchdog.run(
            lambda: QMessageBox.information(self.window,'Aviso','Texto'),
            QMessageBox,'Aviso',info),B.Ok)
        def input_dialog(box):
            self.assertEqual(box.labelText(),'Nombre:')
            self.assertEqual(box.okButtonText(),'Aceptar');self.assertEqual(box.cancelButtonText(),'Cancelar')
            box.reject()
        self.assertEqual(self.modal_watchdog.run(
            lambda: QInputDialog.getText(self.window,'Nombre','Nombre:'),
            QInputDialog,'Nombre',input_dialog),('',False))

    def test_unexpected_warning_and_critical_are_dismissed_and_reported(self):
        # These are deliberate negative controls for the watchdog itself, not
        # mocks of any successful recipe action. Both real dialogs must return.
        B=QMessageBox.StandardButton
        for show,title in ((QMessageBox.warning,'Aviso de prueba'),
                           (QMessageBox.critical,'Error de prueba')):
            with self.subTest(title=title):
                result=show(self.window,title,'Contenido diagnóstico')
                self.assertEqual(result,B.NoButton)
                self.assertEqual(len(self.modal_watchdog.errors),1)
                with self.assertRaisesRegex(AssertionError,title+'.*Contenido diagnóstico'):
                    self.modal_watchdog.assert_clean()
                # Consume only the verified, deliberately triggered failure.
                self.modal_watchdog.errors.clear()
