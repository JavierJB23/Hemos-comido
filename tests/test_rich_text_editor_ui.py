"""Exercise actual QTextDocument formats, editor actions and autosave UI."""
import os
import logging
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt, QMimeData, QTimer
from PySide6.QtGui import QFont, QTextCursor, QTextListFormat
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog
from app.dialogs import QMessageBox
from app.rich_text_editor import RichTextEditor, DASH
from app.recipe_notes import RecipeNote, RecipeNotesService
from app.notes_controller import RecipeNotesController
from app.repository import RecipeRepository
from app.recipe_extraction import identify_recipe, reviewed_recipe, analyze_recipes
from app.import_service import ImportService
from app.models import MealType
from app.models import LIBRARY_TYPES
from app.import_review_ui import RecipeReviewDialog
import test_ui

A=Qt.AlignmentFlag
L=QTextListFormat.Style
M=QTextCursor.MoveOperation
K=QTextCursor.MoveMode

class RichEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication(['hc-rich-test'])
    def setUp(self):
        self.editor=RichTextEditor(expand=True); self.editor.resize(420,360); self.editor.show(); self.edit=self.editor.edit
        self.addCleanup(self.cleanup_editor)
    def cleanup_editor(self): self.editor.close(); self.editor.deleteLater(); self.app.processEvents()
    def select(self,start,end):
        c=self.edit.textCursor(); c.setPosition(start); c.setPosition(end,K.KeepAnchor); self.edit.setTextCursor(c)
    def format_at(self,pos):
        c=QTextCursor(self.edit.document()); c.setPosition(pos+1); return c.charFormat()
    def text(self,text): self.editor.load_note(RecipeNote(text))
    def click(self,key): self.editor.buttons[key].click()
    def test_bold_only_selected_characters(self):
        self.text('Masa suave'); self.select(0,4); self.click('bold'); self.assertGreaterEqual(self.format_at(0).fontWeight(),QFont.Weight.Bold); self.assertLess(self.format_at(6).fontWeight(),QFont.Weight.Bold)
    def test_italic_only_selected(self):
        self.text('Masa suave'); self.select(0,4); self.click('italic'); self.assertTrue(self.format_at(1).fontItalic()); self.assertFalse(self.format_at(6).fontItalic())
    def test_underline_only_selected(self):
        self.text('Masa suave'); self.select(0,4); self.click('underline'); self.assertTrue(self.format_at(1).fontUnderline()); self.assertFalse(self.format_at(6).fontUnderline())
    def test_combined_formats_and_size(self):
        self.text('Masa suave'); self.select(0,4)
        for k in ('bold','italic','underline'): self.click(k)
        self.editor.size.setCurrentText('18'); f=self.format_at(1); self.assertTrue(f.fontItalic()); self.assertTrue(f.fontUnderline()); self.assertGreaterEqual(f.fontWeight(),QFont.Weight.Bold); self.assertEqual(f.fontPointSize(),18); self.assertNotEqual(self.format_at(6).fontPointSize(),18)
    def test_new_typing_format_without_selection(self):
        self.text('Antes '); self.edit.moveCursor(M.End); self.click('bold'); QTest.keyClicks(self.edit,'nuevo'); self.assertLess(self.format_at(1).fontWeight(),QFont.Weight.Bold); self.assertGreaterEqual(self.format_at(7).fontWeight(),QFont.Weight.Bold)
    def test_keyboard_shortcuts_scope(self):
        self.text('abc'); self.edit.selectAll(); QTest.keyClick(self.edit,Qt.Key.Key_B,Qt.KeyboardModifier.ControlModifier); QTest.keyClick(self.edit,Qt.Key.Key_I,Qt.KeyboardModifier.ControlModifier); QTest.keyClick(self.edit,Qt.Key.Key_U,Qt.KeyboardModifier.ControlModifier); self.assertTrue(self.format_at(0).fontItalic()); self.assertTrue(self.format_at(0).fontUnderline()); self.assertGreaterEqual(self.format_at(0).fontWeight(),QFont.Weight.Bold)
        QTest.keyClick(self.edit,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier); self.assertEqual(self.edit.textCursor().selectedText(),'abc')
    def test_cursor_toolbar_state_and_font_size(self):
        self.text('abcd efgh'); self.select(0,4); self.click('bold'); self.editor.size.setCurrentText('24'); self.edit.moveCursor(M.Start); self.edit.moveCursor(M.Right); self.assertTrue(self.editor.buttons['bold'].isChecked()); self.assertEqual(self.editor.size.currentText(),'24'); self.edit.moveCursor(M.End); self.assertFalse(self.editor.buttons['bold'].isChecked()); self.assertEqual(self.editor.size.currentText(),'12')
    def test_numbered_list_continues_and_ends_on_empty(self):
        self.text('Preparar'); self.edit.moveCursor(M.End); self.click('number'); self.assertEqual(self.edit.textCursor().currentList().format().style(),L.ListDecimal)
        QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClicks(self.edit,'Cocer'); lst=self.edit.textCursor().currentList(); self.assertEqual(lst.count(),2); self.assertEqual(lst.itemNumber(self.edit.textCursor().block()),1)
        QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClick(self.edit,Qt.Key.Key_Return); self.assertIsNone(self.edit.textCursor().currentList())
    def test_bullet_list_continues_and_ends(self):
        self.text('Preparar'); self.edit.moveCursor(M.End); self.click('bullet'); self.assertEqual(self.edit.textCursor().currentList().format().style(),L.ListDisc); QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClicks(self.edit,'Cocer'); self.assertEqual(self.edit.textCursor().currentList().count(),2); QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClick(self.edit,Qt.Key.Key_Return); self.assertIsNone(self.edit.textCursor().currentList())
    def test_dash_list_continues_and_ends(self):
        self.text('Preparar'); self.edit.moveCursor(M.End); self.click('dash'); self.assertEqual(self.edit.toPlainText(),DASH+'Preparar'); self.edit.moveCursor(M.End); QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClicks(self.edit,'Cocer'); self.assertEqual(self.edit.toPlainText(),DASH+'Preparar\n'+DASH+'Cocer'); self.assertTrue(self.editor.buttons['dash'].isChecked()); QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClick(self.edit,Qt.Key.Key_Return); self.assertFalse(self.editor.buttons['dash'].isChecked()); self.assertEqual(self.edit.textCursor().block().text(),'')
    def test_dash_list_multiple_paragraphs_and_roundtrip(self):
        self.text('Uno\nDos'); self.edit.selectAll(); self.click('dash'); note=self.editor.note(); self.assertEqual(note.format,'html'); self.editor.load_note(note); self.assertEqual(self.edit.toPlainText(),DASH+'Uno\n'+DASH+'Dos'); self.edit.moveCursor(M.End); self.assertTrue(self.editor.buttons['dash'].isChecked())
    def test_numbering_selection_and_inserted_middle_step(self):
        self.text('Uno\nTres'); self.edit.selectAll(); self.click('number'); self.edit.moveCursor(M.Start); self.edit.moveCursor(M.EndOfBlock); QTest.keyClick(self.edit,Qt.Key.Key_Return); QTest.keyClicks(self.edit,'Dos'); lst=self.edit.textCursor().currentList(); self.assertEqual(lst.count(),3); self.assertEqual(lst.itemNumber(self.edit.textCursor().block()),1); self.assertEqual(self.edit.toPlainText(),'Uno\nDos\nTres')
    def test_alignment_of_selected_paragraph(self):
        self.text('Uno\nDos'); self.edit.moveCursor(M.End)
        for key,alignment in (('center',A.AlignHCenter),('right',A.AlignRight),('justify',A.AlignJustify),('left',A.AlignLeft)):
            self.click(key); self.assertTrue(self.edit.textCursor().blockFormat().alignment()&alignment); self.assertTrue(self.editor.buttons[key].isChecked()); self.assertFalse(self.edit.document().firstBlock().blockFormat().alignment()&(A.AlignHCenter|A.AlignRight|A.AlignJustify))
    def test_undo_redo_format(self):
        self.text('Masa'); self.edit.selectAll(); self.click('bold'); self.click('undo'); self.assertLess(self.format_at(0).fontWeight(),QFont.Weight.Bold); self.click('redo'); self.assertGreaterEqual(self.format_at(0).fontWeight(),QFont.Weight.Bold)
    def test_clear_selected_format_without_affecting_other_text(self):
        self.text('abc def'); self.edit.selectAll(); self.click('bold'); self.click('italic'); self.editor.size.setCurrentText('20'); self.select(0,3); self.click('clear'); f=self.format_at(1); self.assertFalse(f.fontItalic()); self.assertLess(f.fontWeight(),QFont.Weight.Bold); self.assertEqual(f.fontPointSize(),12); self.assertTrue(self.format_at(5).fontItalic())
    def test_clear_full_paragraph_removes_list_and_alignment(self):
        self.text('abc'); self.edit.selectAll(); self.click('number'); self.click('center'); self.edit.selectAll(); self.click('clear'); self.assertIsNone(self.edit.textCursor().currentList()); self.assertTrue(self.edit.textCursor().blockFormat().alignment()&A.AlignLeft); self.assertEqual(self.edit.toPlainText(),'abc')
    def test_html_paste_basic_formats_and_block_resources(self):
        self.text(''); mime=QMimeData(); mime.setHtml('<p style="background:url(file:///test);font-family:Other"><b>Hola</b> <i>mundo</i><img src="https://bad"><script>evil()</script></p>'); self.edit.insertFromMimeData(mime); self.assertIn('Hola mundo',self.edit.toPlainText()); self.assertNotIn('\ufffc',self.edit.toPlainText()); self.assertNotIn('evil',self.edit.toPlainText()); self.assertGreaterEqual(self.format_at(0).fontWeight(),QFont.Weight.Bold); self.assertTrue(self.format_at(6).fontItalic()); self.assertNotIn('https://bad',self.editor.note().content)
    def test_plain_paste_shortcut_keeps_literal_markup(self):
        self.text(''); self.app.clipboard().setText('<b>literal</b>'); QTest.keyClick(self.edit,Qt.Key.Key_V,Qt.KeyboardModifier.ControlModifier|Qt.KeyboardModifier.ShiftModifier); self.assertEqual(self.edit.toPlainText(),'<b>literal</b>'); self.assertEqual(self.editor.note(),RecipeNote('<b>literal</b>'))
    def test_plain_legacy_special_characters_roundtrip(self):
        note=RecipeNote('Cocinar a < 180 °C.\n<b>literal</b>\nÑandú, 🥚'); self.editor.load_note(note); self.assertEqual(self.editor.toPlainText(),note.content); self.assertEqual(self.editor.note(),note)
    def test_real_qtextdocument_html_roundtrip_combined_list_alignment(self):
        self.text('Título\nPrimero\nSegundo'); self.select(0,6); self.click('bold'); self.click('italic'); self.click('underline'); self.editor.size.setCurrentText('18'); self.click('center'); self.select(7,len(self.edit.toPlainText())); self.click('number'); note=self.editor.note(); self.assertEqual(note.format,'html'); self.editor.load_note(note); self.assertEqual(self.edit.toPlainText(),'Título\nPrimero\nSegundo'); f=self.format_at(1); self.assertTrue(f.fontItalic()); self.assertTrue(f.fontUnderline()); self.assertGreaterEqual(f.fontWeight(),QFont.Weight.Bold); self.assertEqual(f.fontPointSize(),18); self.assertTrue(self.edit.document().firstBlock().blockFormat().alignment()&A.AlignHCenter); self.assertEqual(self.edit.document().lastBlock().textList().count(),2)
    def test_empty_placeholder_not_persisted(self):
        self.editor.load_note(RecipeNote()); self.assertTrue(self.edit.placeholderText()); self.assertEqual(self.editor.note(),RecipeNote()); self.edit.insertPlainText('x'); self.edit.selectAll(); self.edit.textCursor().removeSelectedText(); self.assertEqual(self.editor.note(),RecipeNote())
    def test_toolbar_icons_and_minimum_width(self):
        self.editor.resize(300,300); self.app.processEvents(); self.assertTrue(self.editor.buttons['expand'].isVisible()); self.assertFalse(self.editor.buttons['expand'].icon().isNull()); self.assertFalse(self.editor.buttons['number'].icon().isNull()); self.assertGreaterEqual(self.editor.width(),self.editor.toolbar.minimumSizeHint().width()); self.assertEqual(self.editor.buttons['bold'].toolTip(),'Negrita (Ctrl+B)')

class NotesControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication(['hc-notes-controller'])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.repo=RecipeRepository(Path(self.tmp.name)/'db.sqlite3',logging.getLogger('notes-controller')); imp=ImportService(self.repo,self.repo.logger)
        recipes=[reviewed_recipe(identify_recipe(f'{name}\nIngredientes\nPatata: 100 g','test',kind)) for name,kind in [('A',MealType.COMIDA),('B',MealType.CENA),('C',MealType.DULCES)]]
        imp.apply(analyze_recipes(imp,recipes)); self.ids=[self.repo.list_recipes(k)[0]['id'] for k in LIBRARY_TYPES]; self.editor=RichTextEditor(status=True); self.controller=RecipeNotesController(RecipeNotesService(self.repo),self.editor,self.repo.logger,self.editor); self.addCleanup(self.cleanup_editor); self.controller.select(self.ids[0])
    def cleanup_editor(self): self.controller.timer.stop(); self.editor.close(); self.editor.deleteLater(); self.app.processEvents()
    def test_timer_debounce_commits_after_idle(self):
        self.editor.edit.insertPlainText('Nota'); self.assertTrue(self.controller.timer.isActive()); self.assertNotEqual(self.repo.preparation_for(self.ids[0]),'Nota'); QTest.qWait(950); self.assertEqual(self.repo.preparation_for(self.ids[0]),'Nota'); self.assertEqual(self.editor.status.text(),'Cambios guardados')
    def test_change_recipe_flushes_before_timer(self):
        self.editor.edit.insertPlainText('A última'); self.controller.select(self.ids[1]); self.assertEqual(self.repo.preparation_for(self.ids[0]),'A última'); self.assertEqual(self.editor.toPlainText(),''); self.assertFalse(self.controller.timer.isActive())
    def test_rapid_selection_across_three_categories(self):
        for rid,value in zip(self.ids,['A','B','C']): self.controller.select(rid); self.editor.edit.insertPlainText(value)
        self.controller.select(self.ids[0]); self.assertEqual(self.editor.toPlainText(),'A'); self.assertEqual([self.repo.preparation_for(i) for i in self.ids],['A','B','C'])
    def test_programmatic_load_does_not_stage_or_write(self):
        self.repo.save_note(self.ids[1],RecipeNote('B'))
        with patch.object(self.repo,'save_note',wraps=self.repo.save_note) as save:
            self.controller.select(self.ids[1]); self.assertEqual(self.editor.toPlainText(),'B'); self.assertFalse(self.controller.timer.isActive()); self.controller.flush(); save.assert_not_called()
    def test_format_only_changes_autosaved(self):
        self.editor.setPlainText('Paso'); self.controller.flush(); self.editor.edit.selectAll(); self.editor.buttons['bold'].click(); self.assertTrue(self.controller.timer.isActive()); self.controller.flush(); self.assertEqual(self.repo.note_for(self.ids[0]).format,'html')
    def test_failed_write_preserves_text_and_retry_status(self):
        self.editor.edit.insertPlainText('No perder'); before=self.repo.note_for(self.ids[0]);
        with patch.object(self.repo,'save_note',side_effect=sqlite3.OperationalError('disk full')):
            self.assertFalse(self.controller.flush()); self.assertIn('No se pudieron',self.editor.status.text()); self.assertFalse(self.editor.retry.isHidden()); self.assertEqual(self.editor.toPlainText(),'No perder'); self.assertEqual(self.repo.note_for(self.ids[0]),before)
        self.editor.retry.click(); self.assertEqual(self.repo.preparation_for(self.ids[0]),'No perder'); self.assertEqual(self.editor.status.text(),'Cambios guardados')
    def test_failed_switch_preserves_pending_under_original_id(self):
        self.editor.edit.insertPlainText('A pendiente')
        with patch.object(self.repo,'save_note',side_effect=sqlite3.OperationalError('disk full')): self.controller.select(self.ids[1]); self.editor.edit.insertPlainText('B pendiente'); self.assertIn(self.ids[0],self.controller.store.pending); self.assertEqual(self.controller.store.pending[self.ids[0]].content,'A pendiente')
        self.controller.flush(); self.assertEqual(self.repo.preparation_for(self.ids[0]),'A pendiente'); self.assertEqual(self.repo.preparation_for(self.ids[1]),'B pendiente')

class NotesApplicationUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication(['hc-notes-ui'])
    def setUp(self):
        self.tmp,self.window=test_ui.Block02UiTests.build_window(self); self.addCleanup(self.tmp.cleanup); self.addCleanup(self.cleanup_window)
        self.repo=self.window.repository; self.page=self.window.library_page
        recipes=[reviewed_recipe(identify_recipe(f'{name}\nIngredientes\nPatata: 100 g','test',kind)) for name,kind in [('A',MealType.COMIDA),('B',MealType.COMIDA),('C',MealType.CENA),('D',MealType.DULCES)]]
        self.window.service.apply(analyze_recipes(self.window.service,recipes)); self.window.show(); self.window.show_library(); self.app.processEvents(); self.select(MealType.COMIDA,0)
    def cleanup_window(self): self.window.close(); self.window.deleteLater(); self.app.processEvents()
    def select(self,kind,row=0): self.page.tabs.setCurrentIndex(list(LIBRARY_TYPES).index(kind)); self.page.tables[kind].selectRow(row); self.app.processEvents(); self.page._update_detail_layout(); self.app.processEvents()
    def test_live_notes_save_on_recipe_switch_and_tab_change(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.edit.insertPlainText('Primera'); self.select(MealType.COMIDA,1); second=self.page.selected_recipe_id(); self.page.notes_preview.edit.insertPlainText('Segunda'); self.select(MealType.CENA); self.assertEqual(self.repo.preparation_for(rid),'Primera'); self.assertEqual(self.repo.preparation_for(second),'Segunda'); self.select(MealType.DULCES); self.page.notes_preview.edit.insertPlainText('Dulce'); self.select(MealType.COMIDA,0); self.assertEqual(self.page.notes_preview.toPlainText(),'Primera')
    def test_home_flushes_pending_and_reopen_restores(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.edit.insertPlainText('Antes de salir'); self.window.show_home(); self.assertEqual(self.repo.preparation_for(rid),'Antes de salir'); self.window.show_library(); self.select(MealType.COMIDA); self.assertEqual(self.page.notes_preview.toPlainText(),'Antes de salir')
    def test_close_window_flushes_without_wait(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.edit.insertPlainText('Últimas palabras'); self.window.close(); self.assertEqual(RecipeRepository(self.repo.path,self.repo.logger).preparation_for(rid),'Últimas palabras')
    def drive_modal(self,fn,invoke):
        errors=[]
        def drive():
            dialog=self.app.activeModalWidget()
            try:
                self.assertIsNotNone(dialog); fn(dialog)
            except BaseException as exc:
                errors.append(exc)
                if dialog: dialog.reject()
        QTimer.singleShot(0,drive); invoke(); self.assertEqual(errors,[])
    def test_expanded_editor_syncs_both_directions_and_flushes(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.setPlainText('Paso inicial'); self.page.notes_preview.edit.selectAll(); self.page.notes_preview.buttons['bold'].click()
        def edit(dialog):
            self.assertEqual(dialog.notes_editor.toPlainText(),'Paso inicial'); self.assertEqual(self.repo.note_for(rid).format,'html'); dialog.notes_editor.edit.moveCursor(M.End); dialog.notes_editor.edit.insertPlainText(' añadido'); dialog.accept()
        self.drive_modal(edit,self.page.show_steps); self.assertEqual(self.page.notes_preview.toPlainText(),'Paso inicial añadido'); self.assertEqual(self.repo.note_for(rid).format,'html'); self.assertIs(self.page.notes_controller.editor,self.page.notes_preview); self.assertFalse(self.page.notes_controller.timer.isActive())
    def test_expanded_button_available_for_short_recipe(self):
        self.assertFalse(self.page.notes_preview.isHidden()); self.assertTrue(self.page.notes_preview.buttons['expand'].isVisible()); self.assertTrue(self.page.steps_button.isHidden())
    def test_edit_kcal_only_preserves_rich_note(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.setPlainText('Título'); self.page.notes_preview.edit.selectAll(); self.page.notes_preview.buttons['bold'].click(); self.page.notes_controller.flush(); before=self.repo.note_for(rid)
        def edit(dialog): self.assertIsInstance(dialog,RecipeReviewDialog); self.assertEqual(dialog.preparation.toPlainText(),'Título'); dialog.kcal.setText('321'); dialog.approve.click()
        self.drive_modal(edit,self.page.edit_selected); self.assertEqual(self.repo.note_for(rid),before); self.assertEqual(self.repo.get_recipe(rid)[0]['kcal'],321)
    def test_edit_cancel_does_not_persist_provisional_format(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.setPlainText('Original'); self.page.notes_controller.flush(); before=self.repo.note_for(rid)
        def edit(dialog): dialog.preparation.setPlainText('Temporal'); dialog.preparation.edit.selectAll(); dialog.preparation.buttons['italic'].click(); dialog.reject()
        self.drive_modal(edit,self.page.edit_selected); self.assertEqual(self.repo.note_for(rid),before); self.assertEqual(self.page.notes_preview.toPlainText(),'Original')
    def test_edit_confirm_persists_rich_preparation(self):
        rid=self.page.selected_recipe_id()
        def edit(dialog): dialog.preparation.setPlainText('Guardada'); dialog.preparation.edit.selectAll(); dialog.preparation.buttons['italic'].click(); dialog.approve.click()
        self.drive_modal(edit,self.page.edit_selected); self.assertEqual(self.repo.note_for(rid).format,'html'); self.assertEqual(self.page.notes_preview.toPlainText(),'Guardada')
    def test_delete_with_pending_flushes_and_no_orphan(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.setPlainText('Pendiente')
        def confirm(dialog): self.assertIsInstance(dialog,QMessageBox); dialog.button(QMessageBox.StandardButton.Yes).click()
        self.drive_modal(confirm,self.page.delete_selected); self.assertIsNone(self.repo.get_recipe(rid)); self.assertIsNone(self.repo.note_for(rid)); self.assertFalse(self.page.notes_controller.timer.isActive()); self.assertNotIn(rid,self.page.notes_controller.store.pending)
    def test_delete_cancel_preserves_note(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.setPlainText('Pendiente')
        self.drive_modal(lambda dialog:dialog.button(QMessageBox.StandardButton.No).click(),self.page.delete_selected); self.assertEqual(self.repo.preparation_for(rid),'Pendiente')
    def test_failed_close_retains_pending_and_blocks_close(self):
        rid=self.page.selected_recipe_id(); self.page.notes_preview.setPlainText('Pendiente')
        with patch.object(self.repo,'save_note',side_effect=sqlite3.OperationalError('disk full')),patch.object(QMessageBox,'warning',return_value=QMessageBox.StandardButton.Ok):
            self.assertFalse(self.window.close()); self.assertTrue(self.window.isVisible()); self.assertIn(rid,self.page.notes_controller.store.pending)
        self.assertTrue(self.window.close()); self.assertEqual(self.repo.preparation_for(rid),'Pendiente')
