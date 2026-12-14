"""Selection through the dialog QWindow, not direct calls to choose().

Runs on offscreen as part of the full suite and separately with QT_QPA_PLATFORM
=windows in CI. QTest injects Qt window events; this is not physical hardware.
"""
import os
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QStyle, QStyleOptionComboBox
from app.ingredient_table import UnitCombo
from app.manual_recipe_ui import ManualRecipeDialog
from app.import_review_ui import RecipeReviewDialog
from app.recipe_extraction import IngredientDraft, RecipeDraft, _ingredient
from app.recipe_library_service import RecipeLibraryService
from app.models import MealType
from test_block08_ui import ModalWatchdog
import test_ui


def click_window(widget, point, *, before_release=None, trace=lambda message: None):
    """Use window-local coordinates derived from actual widget geometry."""
    trace('obtener QWindow')
    window = widget.window().windowHandle()
    if window is None:
        raise AssertionError('No existe QWindow del diálogo')
    pos = window.mapFromGlobal(widget.mapToGlobal(point))
    trace(f'mousePress: {pos.x()},{pos.y()}')
    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    trace('mousePress: retornó')
    try:
        if before_release is not None:
            before_release()
    finally:
        trace('mouseRelease: inicio')
        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    trace('mouseRelease: retornó; processEvents')
    QApplication.processEvents()
    trace('processEvents: completado')


def open_window_units(case, combo, *, trace=lambda message: None):
    opt = QStyleOptionComboBox(); combo.initStyleOption(opt)
    arrow = combo.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, opt,
                                        QStyle.SubControl.SC_ComboBoxArrow, combo)
    trace('flecha: pulsación')
    click_window(combo, arrow.center(),trace=trace)
    view = combo.unit_completer.popup()
    case.assertTrue(view.isVisible(), 'La flecha real debe abrir el desplegable')
    case.assertIs(combo.unit_completer.owner, combo)
    case.assertEqual(combo.unit_completer.mode, 'all')
    trace('lista abierta y propietario comprobado')
    return view


def choose_window_option(case, combo, value, *, trace=lambda message: None):
    trace(f'localizar opción {value!r}')
    view = combo.unit_completer.popup(); model = view.model()
    case.assertTrue(view.isVisible())
    values = [model.index(i,0).data() for i in range(model.rowCount())]
    case.assertIn(value, values)
    index = model.index(values.index(value), 0)
    trace('desplazar hasta opción')
    view.scrollTo(index); QApplication.processEvents()
    trace('desplazamiento terminado')
    rect = view.visualRect(index)
    case.assertTrue(view.viewport().rect().contains(rect.center()))
    def after_press():
        # The old router could hide the list at the QWindow press, before
        # QListView emitted clicked on release.
        case.assertTrue(view.isVisible(), 'Se ocultó la lista antes de soltar el ratón')
        case.assertIs(combo.unit_completer.owner, combo)
    trace('opción: pulsación')
    click_window(view.viewport(), rect.center(), before_release=after_press, trace=trace)
    trace('opción: comprobar confirmación')
    case.assertFalse(view.isVisible())
    case.assertEqual(combo.currentText(), value)
    case.assertEqual(combo.lineEdit().text(), value)
    table = combo._table; row = combo._ingredient_index.row()
    case.assertEqual(table.item(row,2).text(), value)
    case.assertEqual(table.draft_row(row,live=True).unit, value)
    case.assertEqual((table.currentRow(),table.currentColumn()),(row,2))
    case.assertIn(QApplication.focusWidget(),(combo,combo.lineEdit()))
    trace(f'opción confirmada: visible/modelo/borrador={value!r}; foco correcto')


class WindowSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(['hc-window-selection'])
        if os.environ.get('HC_REQUIRE_NATIVE_SELECTION') == '1':
            if QGuiApplication.platformName().lower() != 'windows':
                raise AssertionError('Se requiere backend windows, no '+QGuiApplication.platformName())
        print('Backend selección QWindow:', QGuiApplication.platformName(), flush=True)

    def setUp(self):
        self.tmp,self.window = test_ui.Block02UiTests().build_window()
        self.lib = RecipeLibraryService(self.window.repository)
        self.window.show(); self.app.processEvents()
        self.guard = ModalWatchdog(); self.addCleanup(self.guard.close)
        self.addCleanup(self.cleanup_window)

    def cleanup_window(self):
        self.window.close(); self.window.deleteLater(); self.app.processEvents(); self.tmp.cleanup()

    def show(self, dialog):
        self.addCleanup(self.cleanup_dialog, dialog)
        dialog.show(); dialog.raise_(); dialog.activateWindow()
        self.assertTrue(QTest.qWaitForWindowExposed(dialog, 3000), 'Diálogo no expuesto')
        self.app.processEvents()
        return dialog

    def cleanup_dialog(self, dialog):
        dialog.hide(); dialog.deleteLater(); self.app.processEvents()

    def manual(self, title, name, amount, unit=''):
        dialog = self.show(ManualRecipeDialog(self.lib,self.window))
        dialog.name.setText(title); dialog.kind.setCurrentIndex(1)
        for c,v in enumerate((name,amount,unit)):
            dialog.table.item(0,c).setText(v)
        return dialog

    def select(self, dialog, row, value):
        combo = dialog.table.cellWidget(row,2)
        self.assertIsInstance(combo,UnitCombo)
        open_window_units(self,combo)
        choose_window_option(self,combo,value)
        return combo

    def test_existing_recipe_native_units_qualitative_and_reopen(self):
        rid=self.lib.create(RecipeDraft('manual','Costillas al horno','',MealType.COMIDA,
            [IngredientDraft('Costillas de cerdo','750','g'),IngredientDraft('Sal','1','Pizca'),
             _ingredient('2 filetes de pollo (300 g en total)'),IngredientDraft('Arroz','150','g')],
            preparation='Preparación original'))
        before=self.window.repository.get_recipe(rid)[1]
        d=self.show(RecipeReviewDialog([self.lib.draft_for(rid)],self.window,edit_mode=True))
        self.assertNotIn('Comprueba los datos con el documento antes de aprobar.',[w.text() for w in d.findChildren(QLabel)])
        self.select(d,0,'kg')
        self.assertEqual(d.table.draft_row(0).quantity,'750')
        amount=d.table.cellWidget(0,1);click_window(amount,amount.rect().center())
        QTest.keyClick(amount,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(amount,'0,75')
        self.assertEqual(d.table.preview_label.text(),'750 g')
        self.assertIn('0,75 kg',d.table.preview_label.toolTip())
        self.select(d,1,'al gusto')
        self.assertEqual(d.table.item(1,1).text(),'');self.assertEqual(d.table.cellWidget(1,1).text(),'')
        self.assertEqual(d.table.draft_row(1).quantity,'');self.assertEqual(d.table.preview_label.text(),'')
        self.select(d,2,'kg');self.assertNotIn('300 g',d.table.draft_row(2).raw)
        self.select(d,2,'filete');self.assertEqual(d.table.draft_row(2).unit,'filete')
        # Deliberately change the explicit-weight row to a different unit at save.
        self.select(d,2,'g')
        d.approve.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        self.lib.edit(rid,d.approved_recipes[0]);rows=self.window.repository.get_recipe(rid)[1]
        self.assertEqual((rows[0]['quantity_value'],rows[0]['unit_raw']),('0.75','kg'))
        self.assertEqual((rows[1]['quantity_value'],rows[1]['unit_raw']),(None,'al gusto'))
        self.assertEqual(rows[2]['unit_raw'],'g');self.assertNotIn('300 g',rows[2]['raw_text'])
        self.assertEqual(rows[3],before[3]);self.assertEqual(self.window.repository.note_for(rid).content,'Preparación original')
        reopened=self.show(RecipeReviewDialog([self.lib.draft_for(rid)],self.window,edit_mode=True))
        self.assertEqual([reopened.table.cellWidget(r,2).currentText() for r in range(4)],['kg','al gusto','g','g'])
        self.assertEqual(reopened.table.item(1,1).text(),'')

    def test_search_window_click_and_keyboard_persist_alias(self):
        d=self.manual('Carne pollo selección','carne pollo','2')
        combo=d.table.cellWidget(0,2);edit=combo.lineEdit();click_window(edit,edit.rect().center())
        QTest.keyClicks(edit,'filet');self.assertEqual(combo.currentText(),'filet')
        choose_window_option(self,combo,'filete')
        self.assertEqual(d.table.preview_label.text(),'≈ 260 g');self.assertIn('130 g',d.table.preview_label.toolTip())
        QTest.keyClick(edit,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(edit,'file')
        QTest.keyClick(edit,Qt.Key.Key_Down);QTest.keyClick(edit,Qt.Key.Key_Return)
        self.assertEqual(combo.currentText(),'filete');self.assertEqual(d.table.draft_row(0).unit,'filete')
        self.assertEqual(d.table.preview_label.text(),'≈ 260 g')
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        row=self.window.repository.get_recipe(d.recipe_id)[1][0]
        self.assertEqual((row['name'],row['quantity_value'],row['unit_raw']),('carne pollo','2','filete'))
        self.assertEqual(self.lib.draft_for(d.recipe_id).ingredients[0].unit,'filete')

    def test_general_dropdown_scroll_outside_and_qualitative_explicit_only(self):
        d=self.manual('Agua selección','agua','1')
        combo=self.select(d,0,'L');self.assertEqual(d.table.preview_label.text(),'1000 ml')
        self.select(d,0,'ml');self.assertEqual(d.table.draft_row(0).quantity,'1');self.assertEqual(d.table.preview_label.text(),'1 ml')
        self.select(d,0,'taza métrica');self.assertIn('250 ml',d.table.preview_label.text())
        # Outside click closes without choosing or erasing an amount.
        open_window_units(self,combo);click_window(d.name,d.name.rect().center())
        self.assertFalse(combo.unit_completer.popup().isVisible());self.assertEqual(d.table.draft_row(0).quantity,'1')
        # Exercise successive rows; selection may clear quantity only on confirmation.
        d.add_button.click();self.app.processEvents()
        for c,v in enumerate(('Sal','1','Pizca')):d.table.item(1,c).setText(v)
        salt=d.table.cellWidget(1,2);edit=salt.lineEdit();click_window(edit,edit.rect().center())
        QTest.keyClick(edit,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(edit,'al gus')
        self.assertEqual(d.table.draft_row(1).quantity,'1')
        choose_window_option(self,salt,'al gusto');self.assertEqual(d.table.draft_row(1).quantity,'')
        for value in ('opcional','cantidad necesaria','sin cantidad indicada'):
            d.table.item(1,1).setText('2');self.select(d,1,value)
            self.assertEqual(d.table.draft_row(1).quantity,'');self.assertEqual(d.table.preview_label.text(),'')
        self.select(d,0,'L');self.assertEqual(d.table.draft_row(0).quantity,'1')
        self.assertFalse(any('Cantidad opcional:' in label.text() for label in d.findChildren(QLabel)))
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        rows=self.window.repository.get_recipe(d.recipe_id)[1]
        self.assertEqual([(r['quantity_value'],r['unit_raw']) for r in rows],[('1','L'),(None,'sin cantidad indicada')])
