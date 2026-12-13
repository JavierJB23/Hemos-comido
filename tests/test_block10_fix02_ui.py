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
        QTest.mouseClick(combo,Qt.MouseButton.LeftButton,pos=arrow.center());self.app.processEvents();self.assertTrue(combo.unit_completer.popup().isVisible());self.assertEqual(combo.unit_completer.mode,'all');self.assertFalse(combo.view().isVisible())
        QTest.keyClick(combo.unit_completer.popup(),Qt.Key.Key_Escape);self.app.processEvents();self.assertFalse(combo.unit_completer.popup().isVisible());self.assertTrue(d.isVisible())
        QTest.keyClick(combo,Qt.Key.Key_F4);self.app.processEvents();self.assertTrue(combo.unit_completer.popup().isVisible());QTest.keyClick(combo.unit_completer.popup(),Qt.Key.Key_Escape);self.app.processEvents();self.assertTrue(d.isVisible())
        if d.table.active_editor is not combo:combo=self.editor(d,0,2)
        self.type_unit(combo,'kg');d.table.finish_edit();self.assertEqual(d.table.item(0,2).text(),'kg')
        # Recompute after changing ingredient and quantity without changing unit.
        d.table.item(0,0).setText('Salmón');d.table.item(0,1).setText('0,5');QTest.qWait(100);self.assertIn('500 g',d.table.preview_label.text());self.assertEqual(d.table.item(0,2).text(),'kg')
        combo=self.editor(d,0,2);self.assertEqual(combo.currentText(),'kg')
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_F4);self.app.processEvents()
        view=combo.unit_completer.popup();self.assertTrue(view.isVisible());model=view.model()
        options=[model.index(i,0).data() for i in range(model.rowCount())]
        self.assertIn('lomo',options)
        from app.unit_editing import options_for
        self.assertEqual(options,[option.value for option in options_for('Salmón')])
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_Escape)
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

    def assert_keyboard_cell(self,d,row,column):
        """Check both the immediate editor and the state after queued Qt work."""
        self.app.processEvents()
        for _ in range(2):
            table=d.table
            self.assertEqual((table.currentRow(),table.currentColumn()),(row,column))
            editor=table.indexWidget(table.currentIndex())
            self.assertIsInstance(editor,UnitCombo if column==2 else QLineEdit)
            self.assertIs(table.active_editor,editor)
            self.assertEqual((table.active_index.row(),table.active_index.column()),(row,column))
            if column==2:self.assertIn(self.app.focusWidget(),(editor,editor.lineEdit()))
            else:self.assertIs(self.app.focusWidget(),editor)
            QTest.qWait(85)
        self.guard.assert_clean()
        return editor

    def step_keyboard(self,d,widget,key,row,column,modifiers=Qt.KeyboardModifier.NoModifier):
        changes=[]
        def changed(r,c,*args):changes.append((r,c))
        d.table.currentCellChanged.connect(changed)
        try:
            QTest.keyClick(widget,key,modifiers)
            editor=self.assert_keyboard_cell(d,row,column)
            self.assertEqual(changes,[(row,column)],'Una pulsación debe producir un único desplazamiento')
            return editor
        finally:d.table.currentCellChanged.disconnect(changed)

    def test_repeated_tab_backtab_on_nonfirst_row_with_and_without_completion(self):
        d=self.manual('Navegacion repetida')
        QTest.mouseClick(d.add_button,Qt.MouseButton.LeftButton)
        name=self.assert_keyboard_cell(d,1,0);QTest.keyClicks(name,'Pechuga de pollo')
        amount=self.step_keyboard(d,name,Qt.Key.Key_Tab,1,1);QTest.keyClicks(amount,'250')
        combo=self.step_keyboard(d,amount,Qt.Key.Key_Tab,1,2)
        for unit,key,modifiers,has_popup in (
                ('g',Qt.Key.Key_Backtab,Qt.KeyboardModifier.NoModifier,True),
                ('montoncitos',Qt.Key.Key_Tab,Qt.KeyboardModifier.ShiftModifier,False),
                ('g',Qt.Key.Key_Tab,Qt.KeyboardModifier.ShiftModifier,True),
                ('montoncitos',Qt.Key.Key_Backtab,Qt.KeyboardModifier.NoModifier,False)):
            edit=self.type_unit(combo,unit)
            self.assertEqual(combo.unit_completer.popup().isVisible(),has_popup)
            amount=self.step_keyboard(d,edit,key,1,1,modifiers)
            self.assertEqual(amount.text(),'250');self.assertEqual(d.table.item(1,2).text(),unit)
            combo=self.step_keyboard(d,amount,Qt.Key.Key_Tab,1,2)
            self.assertEqual(combo.lineEdit().text(),unit)
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        rows=self.window.repository.get_recipe(d.recipe_id)[1]
        self.assertEqual((rows[1]['name'],rows[1]['quantity_value'],rows[1]['unit_raw']),('Pechuga de pollo','250','montoncitos'))

    def test_tab_from_completion_popup_and_stale_editor_session(self):
        d=self.manual('Popup y sesion de edicion')
        QTest.mouseClick(d.add_button,Qt.MouseButton.LeftButton)
        name=self.assert_keyboard_cell(d,1,0);QTest.keyClicks(name,'Arroz')
        amount=self.step_keyboard(d,name,Qt.Key.Key_Tab,1,1);QTest.keyClicks(amount,'150')
        combo=self.step_keyboard(d,amount,Qt.Key.Key_Tab,1,2)
        self.type_unit(combo,'g');pop=combo.unit_completer.popup();self.assertTrue(pop.isVisible())
        token=d.table._editor_token
        original_combo=combo
        # Deliver the key to the popup itself, not just the line edit.
        amount=self.step_keyboard(d,pop,Qt.Key.Key_Backtab,1,1)
        self.assertEqual(amount.text(),'150')
        combo=self.step_keyboard(d,amount,Qt.Key.Key_Tab,1,2)
        self.assertEqual(combo.currentText(),'g')
        # Persistent fields have no deferred close callback. Verify the same
        # widget survived the round trip, with a new focus session and no
        # late movement after the event queue has drained.
        self.assertIs(combo, original_combo)
        self.assertIsNot(d.table._editor_token, token)
        self.assertIs(self.assert_keyboard_cell(d,1,2),combo)
        QTest.mouseClick(d.add_button,Qt.MouseButton.LeftButton)
        name=self.assert_keyboard_cell(d,2,0);QTest.keyClicks(name,'Sal')
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        rows=self.window.repository.get_recipe(d.recipe_id)[1]
        self.assertEqual((rows[1]['quantity_value'],rows[1]['unit_raw']),('150','g'))
        self.assertEqual(rows[2]['name'],'Sal')

    def test_review_and_library_edit_repeat_keyboard_navigation(self):
        rid=self.lib.create(RecipeDraft('manual','Navegación biblioteca','',MealType.COMIDA,[IngredientDraft('Arroz','150','g'),IngredientDraft('Ternera','2','filete')]))
        for edit_mode in (True,False):
            drafts=[self.lib.draft_for(rid)] if edit_mode else [RecipeDraft('PC','Importación teclado','',MealType.COMIDA,[IngredientDraft('Arroz','150','g'),IngredientDraft('Ternera','2','filete')])]
            dialog=self.show(RecipeReviewDialog(drafts,self.window,edit_mode=edit_mode))
            # Select an initial cell normally; all subsequent movement is QTest.
            dialog.activateWindow();self.app.processEvents()
            table=dialog.table
            pos=table.visualItemRect(table.item(1,1)).center()
            QTest.mouseClick(table.viewport(),Qt.MouseButton.LeftButton,pos=pos)
            self.app.processEvents()
            if table.active_editor is None:QTest.mouseDClick(table.viewport(),Qt.MouseButton.LeftButton,pos=pos)
            amount=self.assert_keyboard_cell(dialog,1,1)
            for _ in range(3):
                combo=self.step_keyboard(dialog,amount,Qt.Key.Key_Tab,1,2)
                self.assertEqual(combo.currentText(),'filete')
                amount=self.step_keyboard(dialog,combo.lineEdit(),Qt.Key.Key_Backtab,1,1)
                self.assertEqual(amount.text(),'2')
            combo=self.step_keyboard(dialog,amount,Qt.Key.Key_Tab,1,2)
            self.type_unit(combo,'g');dialog.approve.click();self.guard.assert_clean()
            self.assertEqual(dialog.result(),QDialog.DialogCode.Accepted)
            self.assertEqual(dialog.approved_recipes[0].ingredients[1].unit_raw,'g')
            if edit_mode:
                self.lib.edit(rid,dialog.approved_recipes[0]);rows=self.window.repository.get_recipe(rid)[1]
                self.assertEqual((rows[1]['quantity_value'],rows[1]['unit_raw']),('2','g'))

    def test_real_focus_receives_typing_after_keyboard_handoff(self):
        d=self.manual('Escritura con foco real')
        QTest.mouseClick(d.add_button,Qt.MouseButton.LeftButton)
        self.assert_keyboard_cell(d,1,0)
        QTest.keyClicks(self.app.focusWidget(),'Pechuga de pollo')
        self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,1)
        QTest.keyClicks(self.app.focusWidget(),'250')
        # No processEvents/qWait between Tab and the very next character.
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_Tab)
        receiver=self.app.focusWidget();self.assertIsNotNone(receiver)
        QTest.keyClicks(receiver,'g')
        combo=self.assert_keyboard_cell(d,1,2)
        self.assertEqual(combo.currentText(),'g')
        self.assertTrue(combo.unit_completer.popup().isVisible())
        amount=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,1,Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(self.app.focusWidget(),'300');self.assertEqual(amount.text(),'300')
        combo=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,2)
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(self.app.focusWidget(),'kg');self.app.processEvents()
        self.assertEqual(combo.currentText(),'kg')
        amount=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Backtab,1,1)
        self.assertEqual(amount.text(),'300')
        combo=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,2)
        self.assertEqual(combo.currentText(),'kg')
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        rows=self.window.repository.get_recipe(d.recipe_id)[1]
        self.assertEqual((rows[1]['name'],rows[1]['quantity_value'],rows[1]['unit_raw']),('Pechuga de pollo','300','kg'))

    def test_keyboard_completion_arrow_popup_and_intentional_focus_change(self):
        d=self.manual('Popup y foco voluntario')
        combo=self.editor(d,0,2)
        self.assert_keyboard_cell(d,0,2)
        self.type_unit(combo,'file');pop=combo.unit_completer.popup()
        self.assertTrue(pop.isVisible())
        name=self.step_keyboard(d,pop,Qt.Key.Key_Tab,0,0)
        self.assertEqual(d.table.item(0,2).text(),'file')
        combo=self.step_keyboard(d,name,Qt.Key.Key_Backtab,0,2)
        self.assertEqual(combo.currentText(),'file')
        self.type_unit(combo,'file');pop=combo.unit_completer.popup()
        self.assertTrue(pop.isVisible())
        QTest.keyClick(pop,Qt.Key.Key_Down);self.app.processEvents()
        self.assertTrue(pop.currentIndex().isValid())
        selected=pop.currentIndex().data();self.assertTrue(selected.startswith('filete'))
        QTest.keyClick(pop,Qt.Key.Key_Return);self.app.processEvents()
        self.assertEqual(d.table.draft_row(0,live=True).unit,selected)
        combo=self.editor(d,0,2);self.assert_keyboard_cell(d,0,2)
        opt=QStyleOptionComboBox();combo.initStyleOption(opt)
        arrow=combo.style().subControlRect(QStyle.ComplexControl.CC_ComboBox,opt,QStyle.SubControl.SC_ComboBoxArrow,combo)
        QTest.mouseClick(combo,Qt.MouseButton.LeftButton,pos=arrow.center());self.app.processEvents()
        self.assertTrue(combo.unit_completer.popup().isVisible())
        amount=self.step_keyboard(d,combo.unit_completer.popup(),Qt.Key.Key_Backtab,0,1)
        self.assertEqual(amount.text(),'2');self.assertEqual(d.table.item(0,2).text(),selected)
        # A click outside immediately after Tab must remain authoritative.
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_Tab)
        QTest.mouseClick(d.name,Qt.MouseButton.LeftButton)
        self.app.processEvents();QTest.qWait(85)
        self.assertIs(self.app.focusWidget(),d.name)
        self.assertIsNone(d.table.active_editor)
        self.assertFalse(combo.unit_completer.popup().isVisible())
        self.assertEqual(d.table.item(0,1).text(),'2')
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        row=self.window.repository.get_recipe(d.recipe_id)[1][0]
        self.assertEqual((row['quantity_value'],row['unit_raw']),('2',selected))

    def test_persistent_fields_and_single_child_suggestion_view(self):
        d=self.manual('Campos persistentes')
        QTest.mouseClick(d.add_button,Qt.MouseButton.LeftButton)
        table=d.table
        name=self.assert_keyboard_cell(d,1,0)
        QTest.keyClicks(self.app.focusWidget(),'Arroz')
        amount=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,1)
        QTest.keyClicks(self.app.focusWidget(),'150')
        combo=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,2)
        self.assertIs(combo,table.cellWidget(1,2))
        self.assertIs(name,table.cellWidget(1,0))
        self.assertIs(amount,table.cellWidget(1,1))
        view=combo.unit_completer.popup()
        for unit in ('g','montoncitos','kg','g','file'):
            QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
            QTest.keyClicks(self.app.focusWidget(),unit)
            self.assertEqual(combo.currentText(),unit)
            if unit!='montoncitos':
                self.assertTrue(view.isVisible());self.assertFalse(view.isWindow())
                self.assertIs(view.window(),d)
                self.assertFalse(combo.view().isVisible())
            else:self.assertFalse(view.isVisible())
            self.assertIs(self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,1,Qt.KeyboardModifier.ShiftModifier),amount)
            self.assertEqual(amount.text(),'150')
            self.assertIs(self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,1,2),combo)
            self.assertEqual(combo.currentText(),unit)
            self.assertIs(combo.unit_completer.popup(),view)
        self.assertFalse(view.isVisible())
        # The same widget and model remain coherent after changing the unit.
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(self.app.focusWidget(),'kg')
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        row=self.window.repository.get_recipe(d.recipe_id)[1][1]
        self.assertEqual((row['name'],row['quantity_value'],row['unit_raw']),('Arroz','150','kg'))

    def test_persistent_indices_after_removing_another_row_and_cell_escape(self):
        d=self.manual('Filas persistentes')
        d.add_button.click();self.app.processEvents()
        name=self.assert_keyboard_cell(d,1,0);QTest.keyClicks(name,'Arroz')
        amount=self.step_keyboard(d,name,Qt.Key.Key_Tab,1,1);QTest.keyClicks(amount,'250')
        combo=self.step_keyboard(d,amount,Qt.Key.Key_Tab,1,2);self.type_unit(combo,'g')
        self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Backtab,1,1)
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(self.app.focusWidget(),'300')
        QTest.keyClick(self.app.focusWidget(),Qt.Key.Key_Escape)
        self.assertEqual(amount.text(),'250');self.assertTrue(d.isVisible())
        # Removing the first row is a real data mutation, not simulated navigation.
        d.table.removeRow(0)
        self.assertIs(d.table.cellWidget(0,0),name)
        self.assertIs(d.table.cellWidget(0,1),amount)
        self.assertIs(d.table.cellWidget(0,2),combo)
        self.assertEqual(d.table.draft_row(0).unit,'g')
        self.editor(d,0,1)
        self.assertIs(self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Tab,0,2),combo)
        self.assertEqual(combo.currentText(),'g')
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        rows=self.window.repository.get_recipe(d.recipe_id)[1]
        self.assertEqual([(r['name'],r['quantity_value'],r['unit_raw']) for r in rows],[('Arroz','250','g')])

    def test_preview_confirmation_repeated_same_qt_process(self):
        # Alternate mouse and keyboard confirmation; check immediately, without
        # waiting or calling update_preview from the test. Close each dialog
        # and process its deferred deletion before opening the next one.
        from PySide6.QtCore import QCoreApplication, QEvent
        for i in range(6):
            d=ManualRecipeDialog(self.lib,self.window)
            try:
                d.show();d.activateWindow();self.app.processEvents()
                QTest.keyClicks(d.name,f'Preview repetida {i}');d.kind.setCurrentIndex(1)
                for c,v in enumerate(('Ternera','2','')):d.table.item(0,c).setText(v)
                combo=self.editor(d,0,2);edit=self.type_unit(combo,'file');view=combo.unit_completer.popup()
                self.assertTrue(view.isVisible());model=view.model()
                values=[model.index(j,0).data() for j in range(model.rowCount())]
                self.assertIn('filete',values);index=model.index(values.index('filete'),0)
                if i%2==0:
                    view.scrollTo(index)
                    QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=view.visualRect(index).center())
                else:
                    for _ in range(index.row()+1):QTest.keyClick(edit,Qt.Key.Key_Down)
                    self.assertEqual(view.currentIndex().data(),'filete')
                    QTest.keyClick(edit,Qt.Key.Key_Return)
                self.assertEqual(d.table.draft_row(0,live=True).unit,'filete')
                self.assertIn('300 g',d.table.preview_label.text())
                self.assertFalse(view.isVisible())
                self.assertIn(self.app.focusWidget(),(combo,combo.lineEdit()))
                self.assertIs(d.table.active_editor,combo)
                d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
                row=self.window.repository.get_recipe(d.recipe_id)[1][0]
                self.assertEqual((row['name'],row['quantity_value'],row['unit_raw']),('Ternera','2','filete'))
            finally:
                d.hide();d.deleteLater()
                QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
                self.app.processEvents()

    def test_preview_live_model_focus_and_row_changes(self):
        d=self.manual('Preview filas');table=d.table
        combo=self.editor(d,0,2);self.type_unit(combo,'filete')
        QTest.keyClick(combo.lineEdit(),Qt.Key.Key_Return)
        self.assertIn('300 g',table.preview_label.text())
        amount=self.step_keyboard(d,self.app.focusWidget(),Qt.Key.Key_Backtab,0,1)
        QTest.keyClick(amount,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(amount,'3')
        self.assertIn('450 g',table.preview_label.text());self.assertIs(self.app.focusWidget(),amount)
        name=self.step_keyboard(d,amount,Qt.Key.Key_Backtab,0,0)
        QTest.keyClick(name,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(name,'Pollo')
        self.assertIn('390 g',table.preview_label.text());self.assertIs(self.app.focusWidget(),name)
        self.assertEqual(table.draft_row(0).unit,'filete')
        combo=self.editor(d,0,2);self.type_unit(combo,'montoncitos')
        self.assertIn('Sin equivalencia específica',table.preview_label.text())
        self.assertEqual(table.draft_row(0).unit,'montoncitos')
        table.item(0,1).setText('');self.type_unit(combo,'al gusto')
        self.assertIn('cantidad no especificada',table.preview_label.text())
        self.assertEqual(table.preview_label.toolTip(),'')
        # Change the selected row while the last typed text is fresh. No
        # queued preview from row zero may overwrite the result of row one.
        d.add_button.click();self.app.processEvents()
        for c,v in enumerate(('Arroz','0,5','kg')):table.item(1,c).setText(v)
        self.assertIn('500 g',table.preview_label.text())
        self.editor(d,0,1);self.assertIn('cantidad no especificada',table.preview_label.text())
        self.editor(d,1,1);self.assertIn('500 g',table.preview_label.text())
        QTest.qWait(100);self.assertIn('500 g',table.preview_label.text())
        # Remove the selected row through the production action.
        d.remove_button.click();self.assertEqual(table.rowCount(),1)
        self.editor(d,0,2);self.assertIn('cantidad no especificada',table.preview_label.text())
        self.assertNotIn('500 g',table.preview_label.text())
        d.save_button.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        row=self.window.repository.get_recipe(d.recipe_id)[1][0]
        self.assertEqual((row['name'],row['quantity_value'],row['unit_raw']),('Pollo',None,'al gusto'))

    def test_preview_loaded_recipe_and_import_draft_switch(self):
        rid=self.lib.create(RecipeDraft('manual','Preview guardada','',MealType.COMIDA,
                [IngredientDraft('Ternera','2','filete')]))
        d=self.show(RecipeReviewDialog([self.lib.draft_for(rid)],self.window,edit_mode=True))
        self.assertIn('300 g',d.table.preview_label.text())
        d.approve.click();self.guard.assert_clean();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
        drafts=[RecipeDraft('PC','Preview uno','',MealType.COMIDA,[IngredientDraft('Ternera','2','filete')]),
                RecipeDraft('Móvil','Preview dos','',MealType.COMIDA,[IngredientDraft('Arroz','0,5','kg')])]
        review=self.show(RecipeReviewDialog(drafts,self.window))
        self.assertIn('300 g',review.table.preview_label.text())
        review.next.click();self.assertEqual(review.index,1);self.assertIn('500 g',review.table.preview_label.text())
        review.previous.click();self.assertEqual(review.index,0);self.assertIn('300 g',review.table.preview_label.text())
        QTest.qWait(100);self.assertIn('300 g',review.table.preview_label.text())
        self.assertEqual(d.table.preview_label.text(),review.table.preview_label.text())
        review.approve.click();self.assertEqual(review.index,1);self.assertIn('500 g',review.table.preview_label.text())
        review.approve.click();self.guard.assert_clean();self.assertEqual(review.result(),QDialog.DialogCode.Accepted)
        self.assertEqual(len(review.approved_recipes),2)
