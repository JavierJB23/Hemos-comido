"""Rendered widget and full-window regressions, executed by the existing Qt runner."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from PySide6.QtCore import QDate, Qt, QPoint
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCalendarWidget
from app.rich_text_editor import RichTextEditor, SIZES
from app.recipe_notes import RecipeNote
from app.import_review_ui import RecipeReviewDialog
from app.recipe_extraction import identify_recipe
from app.recipe_library_service import RecipeLibraryService
from app.models import MealType
from app.ui import WeeklyPage
from app.shopping_models import PantryEntry, RequirementKind
import test_ui

LONG_NAMES=(
    'Hamburguesa de pavo con salteado de brócoli, guisantes y champiñones',
    'Pasta de lentejas con lomo de cerdo al romero y calabacín',
    'Patata rellena veraniega de pollo, tomate cherry y queso de cabra',
    'Sepia al vapor con edamame y vinagreta ligera de cilantro',
)

class QtCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication(['hc04c'])
    def settle(self):
        for _ in range(4): self.app.processEvents()
    def cleanup_widget(self,w):
        w.close(); w.deleteLater(); self.settle()

class FontSelectorTests(QtCase):
    def setUp(self):
        self.editor=RichTextEditor(expand=True); self.editor.resize(820,400); self.editor.show(); self.settle(); self.addCleanup(self.cleanup_widget,self.editor)
    def select(self,start,end):
        c=self.editor.edit.textCursor(); c.setPosition(start); c.setPosition(end,QTextCursor.MoveMode.KeepAnchor); self.editor.edit.setTextCursor(c)
    def assert_label_painted(self,combo):
        combo.ensurePolished(); r=combo.label_rect(); fm=combo.fontMetrics()
        self.assertGreaterEqual(r.width(),fm.horizontalAdvance(combo.currentText())+2)
        self.assertGreaterEqual(r.height(),fm.height())
        self.assertGreater(r.left(),0); self.assertLess(r.right(),combo.width()-12)
        filled=combo.grab(); index=combo.currentIndex(); old=combo.blockSignals(True)
        try:
            combo.setCurrentIndex(-1); empty=combo.grab()
        finally:
            combo.setCurrentIndex(index); combo.blockSignals(old)
        a,b=filled.toImage(),empty.toImage(); d=filled.devicePixelRatio()
        changed=sum(a.pixel(x,y)!=b.pixel(x,y) for y in range(int(r.top()*d),min(a.height(),int((r.bottom()+1)*d))) for x in range(int(r.left()*d),min(a.width(),int((r.right()+1)*d))))
        self.assertGreater(changed,5,'Numeric label must actually paint pixels, not just return currentText')
    def test_initial_twelve_is_actually_painted(self):
        self.assertEqual(self.editor.size.currentText(),'12'); self.assert_label_painted(self.editor.size)
    def test_selected_eighteen_is_actually_painted(self):
        self.editor.setPlainText('Preparar'); self.editor.edit.selectAll(); self.editor.size.setCurrentText('18'); self.settle()
        self.assertEqual(self.editor.size.currentText(),'18'); self.assert_label_painted(self.editor.size)
    def test_disabled_numeric_value_still_paints(self):
        self.editor.set_editable(False); self.assertEqual(self.editor.size.currentText(),'12'); self.assert_label_painted(self.editor.size)
    def test_cursor_tracks_nonpreset_size_without_document_mutation(self):
        note=RecipeNote('<p><span style="font-size:13.5pt">Texto</span></p>','html'); self.editor.load_note(note); self.editor.edit.moveCursor(QTextCursor.MoveOperation.End)
        before=self.editor.note(); self.editor.sync(); self.assertEqual(self.editor.size.currentText(),'13.5'); self.assertEqual(self.editor.note(),before); self.assert_label_painted(self.editor.size)
    def test_cursor_size_sync_emits_no_edit(self):
        self.editor.setPlainText('A B'); self.select(0,1); self.editor.size.setCurrentText('24'); calls=[]; self.editor.textChanged.connect(lambda:calls.append(1)); before=self.editor.note()
        self.editor.edit.moveCursor(QTextCursor.MoveOperation.End); self.editor.sync(); self.assertEqual(self.editor.size.currentText(),'12'); self.assertEqual(calls,[]); self.assertEqual(self.editor.note(),before)
    def test_size_presets_and_roundtrip(self):
        self.assertEqual([int(self.editor.size.itemText(i)) for i in range(self.editor.size.count())],list(SIZES)); self.editor.setPlainText('Nota'); self.editor.edit.selectAll(); self.editor.size.setCurrentText('28'); note=self.editor.note(); self.editor.load_note(note); self.editor.edit.moveCursor(QTextCursor.MoveOperation.End); self.assertEqual(self.editor.size.currentText(),'28'); self.assert_label_painted(self.editor.size)
    def test_toolbar_single_row_and_italic_icon(self):
        self.assertEqual(self.editor.toolbar.row_count,1); self.assertFalse(self.editor.buttons['italic'].icon().isNull()); self.assertEqual(self.editor.buttons['italic'].toolTip(),'Cursiva (Ctrl+I)')
        self.assertLess(abs(self.editor.buttons['bold'].mapTo(self.editor.toolbar,QPoint()).y()-self.editor.buttons['redo'].mapTo(self.editor.toolbar,QPoint()).y()),6)
    def test_toolbar_wraps_and_all_controls_fit_then_unwraps(self):
        self.editor.resize(310,400); self.settle(); self.assertEqual(self.editor.toolbar.row_count,2); h=self.editor.toolbar.height()
        for control in [self.editor.size,*self.editor.buttons.values()]:
            self.assertTrue(control.isVisible()); pos=control.mapTo(self.editor.toolbar,QPoint()); self.assertGreaterEqual(pos.x(),0); self.assertLessEqual(pos.x()+control.width(),self.editor.toolbar.width()); self.assertLessEqual(pos.y()+control.height(),h)
        self.editor.resize(820,400); self.settle(); self.assertEqual(self.editor.toolbar.row_count,1); self.assertLess(self.editor.toolbar.height(),h)

class WeeklyGeometryTests(QtCase):
    def page(self,active=True,long=False):
        plan=test_ui.simple_plan(start=date(2026,12,9)) if active else None
        if plan and long: plan=replace(plan,slots=tuple(replace(s,recipe_name=LONG_NAMES[i%len(LONG_NAMES)]) for i,s in enumerate(plan.slots)))
        fake=test_ui.FakePlanningService(plan); p=WeeklyPage(fake,test_ui.silent_logger()); p.resize(1440,850); p.show(); p.enter(); self.settle(); self.addCleanup(self.cleanup_widget,p); return p,fake
    def assert_geometry(self,p):
        self.settle(); p._update_day_card_sizes(); self.settle(); cards=p.day_cards
        self.assertEqual(len(cards),7); self.assertEqual(len({(c.width(),c.height()) for c in cards}),1)
        for i,c in enumerate(cards):
            self.assertTrue(c.isVisible()); self.assertTrue(p.cards_canvas.rect().contains(c.geometry()))
            for other in cards[:i]: self.assertFalse(c.geometry().intersects(other.geometry()))
            for label in (c.comida_label,c.cena_label):
                self.assertTrue(c.rect().contains(label.geometry())); self.assertGreaterEqual(label.height(),label.heightForWidth(label.width()))
    def test_compact_header_horizontal_controls(self):
        p,_=self.page(); a=p.date_shell.geometry(); b=p.decide_button.geometry(); self.assertLess(abs(a.center().y()-b.center().y()),4); self.assertLess(a.right(),b.left()); self.assertLess(p.header_panel.height(),160); self.assertTrue(p.helper_message.isHidden())
    def test_desktop_four_three_centered_without_scroll(self):
        p,_=self.page(long=True); self.assert_geometry(p); cards=p.day_cards; self.assertEqual(p._card_columns,4); self.assertEqual(cards[0].y(),cards[3].y()); self.assertEqual(cards[4].y(),cards[6].y()); self.assertLessEqual(abs((cards[0].x()+cards[3].geometry().right())-(cards[4].x()+cards[6].geometry().right())),3); self.assertEqual(p.cards_scroll.verticalScrollBar().maximum(),0)
        top_gap=cards[1].x()-cards[0].geometry().right()-1; bottom_gap=cards[5].x()-cards[4].geometry().right()-1; self.assertLessEqual(abs(top_gap-bottom_gap),2)
    def test_lower_height_adapts_cards(self):
        p,_=self.page(); h=p.day_cards[0].height(); p.resize(1440,620); self.assert_geometry(p); self.assertLess(p.day_cards[0].height(),h)
    def test_restricted_view_uses_scroll_and_preserves_long_names(self):
        p,_=self.page(long=True); p.resize(720,430); self.assert_geometry(p); self.assertLess(p._card_columns,4); self.assertGreater(p.cards_scroll.verticalScrollBar().maximum(),0); self.assertEqual(p.day_cards[0].comida_label.text(),LONG_NAMES[0]); bar=p.cards_scroll.verticalScrollBar(); bar.setValue(bar.maximum()); self.settle(); bottom=p.day_cards[-1].mapTo(p.cards_scroll.viewport(),p.day_cards[-1].rect().bottomRight()); self.assertLess(bottom.y(),p.cards_scroll.viewport().height()); self.assertEqual(p.cards_scroll.horizontalScrollBar().maximum(),0)
    def test_resize_back_restores_four_columns_without_generation(self):
        p,fake=self.page(long=True); p.resize(720,430); self.assert_geometry(p); p.resize(1440,850); self.assert_geometry(p); self.assertEqual(p._card_columns,4); self.assertEqual(fake.generate_calls,[]); self.assertEqual(p.current_plan,fake.active)
    def test_calendar_field_and_arrow_both_open_and_date_is_nondestructive(self):
        p,fake=self.page(); p.calendar_button.click(); self.settle(); self.assertTrue(p.calendar_popup.isVisible()); p.calendar_popup.hide(); QTest.mouseClick(p.date_edit.lineEdit(),Qt.MouseButton.LeftButton); self.settle(); self.assertTrue(p.calendar_popup.isVisible()); p._calendar_date_chosen(QDate(2026,12,10)); self.assertTrue(p.calendar_popup.isHidden()); self.assertEqual(fake.generate_calls,[]); self.assertIn('09/12/2026',p.helper_message.text()); self.assertEqual(p.day_cards[0].date_label.text(),'09/12/2026'); p.enter(); self.assertEqual(p.date_edit.date(),QDate(2026,12,9)); self.assertTrue(p.helper_message.isHidden())
    def test_calendar_headers_and_adjacent_dates(self):
        p,_=self.page(); p._show_calendar_popup(); self.settle(); cal=p.calendar_widget; self.assertEqual(cal.horizontalHeaderFormat(),QCalendarWidget.HorizontalHeaderFormat.ShortDayNames); self.assertEqual(cal.firstDayOfWeek(),Qt.DayOfWeek.Monday); cal.setCurrentPage(2026,12); self.assertEqual(cal.dateTextFormat(QDate(2026,11,30)).foreground().color().name(),'#aaa393'); self.assertGreaterEqual(p.calendar_popup.width(),cal.sizeHint().width())
    def test_empty_plan_hides_cards_and_shopping(self):
        p,_=self.page(active=False); self.assertTrue(all(c.isHidden() for c in p.day_cards)); self.assertFalse(p.future_actions_slot.isHidden()); self.assertTrue(p.pantry_button.isHidden()); self.assertTrue(p.shopping_button.isHidden()); self.assertFalse(p.freezer_button.isHidden()); self.assertIn('Todavía no hay',p.helper_message.text())
    def test_any_start_day_and_only_decide_invokes_generation(self):
        p,fake=self.page(); self.assertEqual(p.day_cards[0].day_label.text(),'MIÉRCOLES'); self.assertEqual(p.day_cards[-1].day_label.text(),'MARTES'); self.assertEqual(p.day_cards[-1].date_label.text(),'15/12/2026'); p.date_edit.setDate(QDate(2026,12,11)); self.assertEqual(fake.generate_calls,[]); p.decide_button.click(); self.assertEqual(fake.generate_calls,[date(2026,12,11)])

class LibraryPresentationTests(QtCase):
    def setUp(self):
        self.tmp,self.window=test_ui.Block02UiTests.build_window(self); self.addCleanup(self.tmp.cleanup); self.addCleanup(self.cleanup_widget,self.window)
        self.repo=self.window.repository; self.window.service.apply(self.window.service.analyze(str(test_ui.FIXTURE))); self.window.show(); self.window.show_library(); self.page=self.window.library_page; self.page.tables[MealType.COMIDA].selectRow(0); self.settle(); self.page._update_detail_layout(); self.settle()
    def test_three_columns_display_actual_data_and_raw_is_unchanged(self):
        rid=self.page.selected_recipe_id(); recipe,ingredients=self.repo.get_recipe(rid); table=self.page.ingredient_table
        self.assertEqual(table.columnCount(),3); self.assertEqual([table.horizontalHeaderItem(i).text() for i in range(3)],['Ingrediente','Cantidad','Unidad']); self.assertEqual(table.rowCount(),len(ingredients))
        for i,ing in enumerate(ingredients):
            self.assertEqual([table.item(i,j).text() for j in range(3)],[ing['name'],ing['quantity_value'] or '—',ing['unit_normalized'] or '—'])
        self.assertEqual(self.repo.get_recipe(rid),(recipe,ingredients)); self.assertTrue(all('raw_text' in ing for ing in ingredients)); self.assertGreater(table.columnWidth(0),table.columnWidth(1)); self.assertGreater(table.columnWidth(0),table.columnWidth(2))
    def test_same_selector_used_in_all_four_contexts(self):
        rid=self.page.selected_recipe_id(); self.repo.save_note(rid,RecipeNote('<p><span style="font-size:18pt">Nota</span></p>','html')); self.page.refresh_library(); self.page.tables[MealType.COMIDA].selectRow(0); self.settle(); self.page.notes_preview.load_note(self.repo.note_for(rid)); dlg=self.page.build_steps_dialog(); self.addCleanup(self.cleanup_widget,dlg)
        edit=RecipeReviewDialog([RecipeLibraryService(self.repo).draft_for(rid)],edit_mode=True); self.addCleanup(self.cleanup_widget,edit); draft=identify_recipe('Receta\nIngredientes\nPatata: 100 g','fixture',MealType.COMIDA); review=RecipeReviewDialog([draft]); self.addCleanup(self.cleanup_widget,review)
        for dialog in (dlg,edit,review): dialog.show()
        self.settle()
        for editor,expected in ((self.page.notes_preview,'18'),(dlg.notes_editor,'18'),(edit.preparation,'18'),(review.preparation,'12')):
            self.assertIsInstance(editor,RichTextEditor); editor.edit.moveCursor(QTextCursor.MoveOperation.End); self.assertEqual(editor.size.currentText(),expected); FontSelectorTests.assert_label_painted(self,editor.size)
        self.assertTrue(review.raw.isReadOnly()); self.assertEqual(review.table.columnCount(),3)
    def test_real_plan_pantry_and_notes_survive_calendar_and_resize(self):
        rid=self.page.selected_recipe_id(); self.repo.save_note(rid,RecipeNote('<p><b>Nota</b></p>','html')); self.page.notes_controller.select(rid); service=self.window.planning_service; shopping=self.window.shopping_service; plan=service.generate_and_persist(date(2026,12,9),generation_seed=314); _,reqs,_=shopping.load_active_context(); item=next(r for r in reqs if r.kind==RequirementKind.QUANTIFIED); shopping.save_pantry([PantryEntry(item.key,item.kind,Decimal('1'),unit=item.unit)])
        def snapshot():
            with closing(sqlite3.connect(self.repo.path)) as conn: return tuple(conn.iterdump())
        before=snapshot(); purchase=shopping.build_active_shopping_list(); self.window.show_weekly(); p=self.window.weekly_page; p.date_edit.setDate(QDate(2026,12,10)); p._show_calendar_popup(); p.calendar_popup.hide(); self.window.resize(900,480); self.settle(); self.window.resize(1440,850); self.settle(); self.window.show_home(); self.window.show_weekly(); self.settle()
        self.assertEqual(p.current_plan,service.load_active()); self.assertEqual(p.current_plan.slots,plan.slots); self.assertEqual(p.date_edit.date(),QDate(2026,12,9)); self.assertEqual(snapshot(),before); self.assertEqual(shopping.build_active_shopping_list(),purchase)
