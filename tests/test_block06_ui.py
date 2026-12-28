"""Qt geometry and real period/navigation integration; Windows runner required."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sqlite3,tempfile,time,unittest,sys,faulthandler
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import QDate, QTimer
import PySide6
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from app.dialogs import QMessageBox
from app.ui import WeeklyPage
from app.models import MealType
from app.models import LIBRARY_TYPES
from app.weekly_generator import GeneratorConfig,GenerationError
from app.shopping_export import export_list
from app.shopping_models import PantryEntry, RequirementKind
from decimal import Decimal
from test_block05 import create_context, START, C,D
import test_ui

def generation_diagnostics(page, name, started):
    future = page._generation_future
    trace = page._generation_progress.snapshot() if page._generation_progress else {}
    state = None if future is None else {
        "running": future.running(), "done": future.done(), "cancelled": future.cancelled(),
        "exception": type(future.exception()).__name__ if future.done() and not future.cancelled() and future.exception() else None,
    }
    phases=dict(trace.get("phases", ()))
    applied_ms = (round(1000*(phases["ui_result_applied"]-phases["worker_result_ready"]), 1)
                  if "ui_result_applied" in phases and "worker_result_ready" in phases else None)
    return {"test": name, "elapsed_s": round(time.monotonic()-started, 3),
            "future": state, "timer_active": page._generation_timer.isActive(),
            "executor_present": page._generation_executor is not None,
            "worker_to_qt_applied_ms": applied_ms, "worker": trace}


def wait_for_generation(case, page, timeout=15):
    # qWait may spend time in native code while the worker needs the Python GIL.
    # Pump real Qt events and explicitly relinquish the GIL between iterations.
    started = time.monotonic()
    deadline = started + timeout
    while page._generation_future is not None:
        case.app.processEvents()
        if page._generation_future is None:
            break
        if time.monotonic() >= deadline:
            diagnostic = generation_diagnostics(page, case.id(), started)
            print("ASYNC TIMEOUT", diagnostic, file=sys.stderr, flush=True)
            faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
            case.fail(f"Generación no aplicada en {timeout}s: {diagnostic}")
        time.sleep(0.01)
    case.assertIsNone(page._generation_future)
    case.assertIsNone(page._generation_executor)
    case.assertFalse(page._generation_timer.isActive())
    case.assertFalse(page._editing_plan)
    case.assertTrue(page.isEnabled())
    print("ASYNC COMPLETE", generation_diagnostics(page,case.id(),started), flush=True)
    case.app.processEvents()


def drain_generation(case, page):
    # Cleanup is not a second chance for a failed assertion. Let a real running
    # transaction finish before disposing of widgets or temporary SQLite files.
    if page._generation_future is None:
        return
    deadline = time.monotonic()+60
    with patch.object(QMessageBox, 'warning'), patch.object(QMessageBox, 'critical'):
        while page._generation_future is not None and time.monotonic()<deadline:
            case.app.processEvents()
            time.sleep(0.01)
        if page._generation_future is not None:
            print("ASYNC CLEANUP JOIN", generation_diagnostics(page,case.id(),deadline-60), file=sys.stderr, flush=True)
            faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
            # Only failure cleanup, never the application or normal test wait.
            # A hung worker will fail the existing outer workflow timeout.
            page._generation_executor.shutdown(wait=True)
            page._finish_long_generation()


class PeriodUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc06'])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'db.sqlite3'
        self.repo,self.plans,self.pantry,self.shopping,self.service,self.pools=create_context(self.db,20);self.service.generator.config=GeneratorConfig(candidate_count=35)
        self.page=WeeklyPage(self.service,self.service.logger);self.addCleanup(self.cleanup_page);self.page.resize(1440,850);self.page.show();self.page.enter();self.settle()
    def settle(self):
        for _ in range(5):self.app.processEvents()
    def wait_worker(self):
        wait_for_generation(self, self.page)
        self.settle()
    def cleanup_page(self):
        drain_generation(self, self.page)
        self.page.close();self.page.deleteLater();self.settle()
    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as c:return tuple(c.iterdump())
    def active(self):return self.plans.load_active()
    def start(self,k):
        self.service.generate_and_persist(START,91,period_type=k);self.page.enter(k);self.settle()
    def visible(self):return [c for c in self.page.day_cards if not c.isHidden()]
    def test_weekly_unchanged(self):
        self.assertEqual(len(self.visible()),7);self.assertTrue(self.page.page_navigation.isHidden());self.assertEqual(self.page.lock_count.text(),'0 de 14 recetas bloqueadas')
    def test_biweekly_pages_and_limits_no_writes(self):
        self.start('biweekly');p=self.page;before=self.snapshot();self.assertEqual(len(self.visible()),7);self.assertFalse(p.prev_page.isEnabled());p.next_page.click();self.settle();self.assertEqual(p.page_index,1);self.assertEqual(len(self.visible()),7);self.assertEqual(p.day_cards[0].date_label.text(),(START+timedelta(days=7)).strftime('%d/%m/%Y'));self.assertFalse(p.next_page.isEnabled());p.prev_page.click();self.assertEqual(p.page_index,0);self.assertEqual(self.snapshot(),before)
    def test_monthly_all_pages_and_centered_last_two(self):
        self.start('monthly');p=self.page;before=self.snapshot()
        for i in range(5):
            p.page_buttons[i].click();self.settle();self.assertEqual(p.page_index,i);self.assertEqual(len(self.visible()),2 if i==4 else 7);self.assertEqual(p.day_cards[0].date_label.text(),(START+timedelta(days=7*i)).strftime('%d/%m/%Y'))
        cards=self.visible();self.assertEqual(cards[0].y(),cards[1].y());center=(cards[0].geometry().left()+cards[1].geometry().right())/2;self.assertLess(abs(center-p.cards_canvas.width()/2),12);self.assertEqual(self.snapshot(),before)
        p.page_buttons[0].click();self.settle();self.assertEqual(len(self.visible()),7);self.assertEqual(p.day_cards[0].y(),p.day_cards[3].y());self.assertEqual(p.day_cards[4].y(),p.day_cards[6].y())
    def test_global_counter_locks_and_repeated_pages(self):
        self.start('monthly');p=self.page;p.day_cards[0].lock_buttons[C].click();p.page_buttons[3].click();p.day_cards[2].lock_buttons[D].click();self.assertEqual(p.lock_count.text(),'2 de 60 recetas bloqueadas');p.page_buttons[0].click();self.assertTrue(p.day_cards[0].lock_buttons[C].isChecked());p.lock_all_button.click();self.assertTrue(all(s.is_locked for s in self.active().slots));self.assertFalse(p.decide_button.isEnabled());p.page_buttons[4].click();self.assertTrue(p.day_cards[0].lock_buttons[D].isChecked());p.unlock_all_button.click();self.assertFalse(any(s.is_locked for s in self.active().slots));self.assertEqual(p.lock_count.text(),'0 de 60 recetas bloqueadas')
    def test_last_page_refresh_targets_real_date_only(self):
        self.start('monthly');p=self.page;p.page_buttons[4].click();p.date_edit.setDate(QDate(2028,2,20));before=self.active();p.day_cards[1].refresh_buttons[D].click();after=self.active();self.assertEqual(before.slots[:-1],after.slots[:-1]);self.assertNotEqual(before.slots[-1].recipe_id,after.slots[-1].recipe_id);self.assertEqual(p.day_cards[1].cena_label.text(),after.slots[-1].recipe_name);self.assertEqual(after.start_date,START);self.assertEqual(p.page_index,4)
    def test_navigation_other_mode_is_nondestructive_and_cancel(self):
        self.page.day_cards[0].lock_buttons[C].click();self.shopping.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('3'),unit='unidades')]);before=self.snapshot();p=self.page;p.enter('monthly');self.settle();self.assertTrue(all(c.isHidden() for c in p.day_cards));self.assertFalse(p.future_actions_slot.isHidden()); self.assertTrue(p.pantry_button.isHidden()); self.assertTrue(p.shopping_button.isHidden()); self.assertFalse(p.freezer_button.isHidden());self.assertFalse(p.active_button.isHidden());self.assertIn('semanal',p.helper_message.text());with_cancel=QMessageBox.StandardButton.No
        with patch.object(QMessageBox,'question',return_value=with_cancel):p.decide_button.click()
        self.assertEqual(self.snapshot(),before);p.enter('weekly');self.assertTrue(p.day_cards[0].lock_buttons[C].isChecked());self.assertEqual(self.snapshot(),before)
    def test_confirm_switch_worker_and_reopen(self):
        p=self.page;p.lock_all_button.click();p.enter('monthly');p.date_edit.setDate(QDate(START.year,START.month,START.day));self.assertTrue(p.decide_button.isEnabled())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):p.decide_button.click()
        self.assertIsNotNone(p._generation_future);self.wait_worker();self.assertEqual(len(self.active().slots),60);self.assertEqual(self.active().period_type,'monthly');self.assertFalse(any(s.is_locked for s in self.active().slots));self.assertTrue(p.isEnabled());p.page_buttons[4].click();p.day_cards[1].lock_buttons[D].click();p.enter('weekly');p.enter('monthly');p.page_buttons[4].click();self.assertTrue(p.day_cards[1].lock_buttons[D].isChecked())
    def test_regeneration_locks_all_pages(self):
        self.start('monthly');p=self.page;p.day_cards[0].lock_buttons[C].click();p.page_buttons[4].click();p.day_cards[1].lock_buttons[D].click();before=self.active();p.decide_button.click();self.wait_worker();after=self.active();self.assertEqual(len(after.slots),60);self.assertEqual(p.current_plan.slots,after.slots);self.assertEqual(before.slots[0],after.slots[0]);self.assertEqual(before.slots[-1],after.slots[-1]);self.assertEqual(p.page_index,4);self.assertEqual(p.lock_count.text(),'2 de 60 recetas bloqueadas')
    def test_worker_failure_preserves_previous_plan(self):
        p=self.page;p.enter('monthly');before=self.snapshot()
        with patch.object(self.service.generator,'generate',side_effect=GenerationError('sin recetas')),patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'warning') as warning:
            p.decide_button.click();self.wait_worker();self.assertTrue(warning.called)
        self.assertEqual(before,self.snapshot());self.assertTrue(p.isEnabled());self.assertIsNone(p.current_plan)
    def test_full_month_new_date_enables_generation_without_mutation(self):
        self.start('monthly');p=self.page;p.lock_all_button.click();before=self.snapshot();self.assertFalse(p.decide_button.isEnabled());q=START+timedelta(days=1);p.date_edit.setDate(QDate(q.year,q.month,q.day));self.assertTrue(p.decide_button.isEnabled());self.assertEqual(before,self.snapshot());p.decide_button.click();self.assertFalse(p.isEnabled());self.wait_worker();after=self.active();self.assertEqual(len(after.slots),60);self.assertEqual(p.current_plan.slots,after.slots);self.assertEqual(after.start_date,q);self.assertFalse(any(s.is_locked for s in after.slots));self.assertEqual(p.page_index,0)
    def test_resize_last_page_and_back(self):
        self.start('monthly');p=self.page;p.page_buttons[4].click();p.resize(720,430);self.settle();self.assertEqual(len(self.visible()),2);self.assertEqual(p.cards_scroll.horizontalScrollBar().maximum(),0);p.resize(1440,850);self.settle();p.page_buttons[1].click();self.settle();self.assertEqual(len(self.visible()),7);self.assertEqual(p._card_columns,4)

    def test_biweekly_worker_and_consecutive_real_generations(self):
        p=self.page
        p.enter('biweekly')
        p.date_edit.setDate(QDate(START.year,START.month,START.day))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            p.decide_button.click()
        self.wait_worker()
        self.assertEqual(len(self.active().slots),28)
        self.assertEqual(p.current_plan.slots,self.active().slots)
        for offset in (1,2):
            day=START+timedelta(days=offset)
            p.date_edit.setDate(QDate(day.year,day.month,day.day))
            p.decide_button.click();self.wait_worker()
            self.assertEqual(self.active().start_date,day)
            self.assertEqual(p.current_plan.slots,self.active().slots)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_monthly_repeated_async_regeneration_and_new_date(self):
        self.start('monthly');p=self.page
        for _ in range(2):
            p.page_buttons[0].click();p.day_cards[0].lock_buttons[C].click()
            p.page_buttons[4].click();p.day_cards[1].lock_buttons[D].click()
            before=self.active();p.decide_button.click();self.wait_worker();after=self.active()
            self.assertEqual(len(after.slots),60)
            self.assertEqual(before.slots[0],after.slots[0]);self.assertEqual(before.slots[-1],after.slots[-1])
            self.assertEqual(p.current_plan.slots,after.slots);self.assertEqual(p.page_index,4)
            self.assertEqual(p.lock_count.text(),'2 de 60 recetas bloqueadas')
            p.lock_all_button.click();self.assertFalse(p.decide_button.isEnabled())
            day=after.start_date+timedelta(days=1)
            p.date_edit.setDate(QDate(day.year,day.month,day.day))
            self.assertTrue(p.decide_button.isEnabled());p.decide_button.click();self.wait_worker()
            self.assertEqual(self.active().start_date,day);self.assertEqual(len(self.active().slots),60)
            self.assertFalse(any(slot.is_locked for slot in self.active().slots))
            self.assertEqual(p.page_index,0);self.assertEqual(p.current_plan.slots,self.active().slots)

    def test_timeout_keeps_real_worker_and_qt_events_continue(self):
        p=self.page; p.enter('monthly')
        release=Event();entered=Event();original=self.service.generator.generate
        def gated(*args,**kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('Test gate not released')
            return original(*args,**kwargs)
        with patch.object(self.service.generator,'generate',side_effect=gated),patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            try:
                before=self.snapshot();p.decide_button.click()
                future=p._generation_future
                self.assertIsNotNone(future)
                self.assertTrue(entered.wait(2))
                ticks=[];QTimer.singleShot(0,lambda:ticks.append(True))
                self.app.processEvents()
                self.assertTrue(ticks)
                self.assertFalse(p.isEnabled())
                self.assertEqual(self.snapshot(),before)
                p.generate_week()  # second launch is rejected
                self.assertIs(p._generation_future,future)
                self.assertFalse(p.close())  # no destruction while running
                print('EXPECTED timeout: comprobación controlada del diagnóstico',flush=True)
                with self.assertRaisesRegex(AssertionError,'Generación no aplicada'):
                    wait_for_generation(self,p,timeout=0)
                self.assertIs(p._generation_future,future)
                self.assertTrue(future.running())
            finally:
                release.set()
                self.wait_worker()
        self.assertEqual(len(self.active().slots),60)
        self.assertEqual(p.current_plan.slots,self.active().slots)

    def test_submission_failure_recovers_controls(self):
        p=self.page;p.enter('monthly');before=self.snapshot()
        with patch.object(ThreadPoolExecutor,'submit',side_effect=RuntimeError('test submit')),patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'warning') as warning:
            p.decide_button.click()
            self.assertTrue(warning.called)
        self.assertEqual(self.snapshot(),before)
        self.assertTrue(p.isEnabled());self.assertTrue(p.decide_button.isEnabled())
        self.assertIsNone(p._generation_future);self.assertIsNone(p._generation_executor)
        self.assertFalse(p._generation_timer.isActive())

    def test_qwait_scheduling_probe(self):
        # Diagnostic of the exact installed Qt/Python binding, not a threshold
        # that assumes a particular Windows scheduler. Real CPU work, no mock.
        ready=Event();go=Event()
        def cpu_work():
            ready.set();go.wait(5)
            return sum(i*i for i in range(500000))
        with ThreadPoolExecutor(max_workers=1) as executor:
            future=executor.submit(cpu_work)
            self.assertTrue(ready.wait(2));go.set()
            started=time.monotonic();QTest.qWait(250)
            old_done=future.done();old_elapsed=time.monotonic()-started
            deadline=time.monotonic()+15
            while not future.done() and time.monotonic()<deadline:
                self.app.processEvents();time.sleep(.01)
            self.assertTrue(future.done())
            self.assertEqual(future.result(),499999*500000*999999//6)
            print('QT scheduling probe',{'python':sys.version.split()[0],'pyside':PySide6.__version__,'done_after_qWait':old_done,'qWait_s':round(old_elapsed,4),'total_s':round(time.monotonic()-started,4)},flush=True)

class LibraryGeometry06Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc06'])
    def setUp(self):
        self.tmp,self.window=test_ui.Block02UiTests.build_window(self);self.addCleanup(self.tmp.cleanup);self.addCleanup(self.cleanup_window)
        from app.models import Recipe, Ingredient
        rows=[]
        for k in LIBRARY_TYPES:
            for i,n in enumerate((0,6,10,32)):
                name=f'Receta {i} con nombre largo, ingredientes variados y preparación enriquecida'
                ingredients=tuple(Ingredient(j+1,f'Ingrediente {j}: 10 g',f'Ingrediente {j}',Decimal('10'),'g','g') for j in range(n))
                rows.append(Recipe(k,name,name.casefold(),Decimal('420') if i%2 else None,ingredients,f'fixture06-{k.value}-{i}','Mi nota.',False,'plain'))
        # Direct persistence of a legacy zero-ingredient record, which today's importer rejects.
        self.window.repository.apply_import(rows,[])
        self.window.resize(1440,850);self.window.show();self.window.show_library();self.page=self.window.library_page;self.settle()
    def settle(self):
        for _ in range(5):self.app.processEvents()
    def cleanup_window(self):self.window.close();self.window.deleteLater();self.settle()
    def select(self,k,row):
        self.page.tabs.setCurrentIndex(list(LIBRARY_TYPES).index(k));self.page.tables[k].selectRow(row);self.settle();self.page._update_detail_layout();self.settle()
    def assert_compact(self):
        p=self.page;header=p.detail_layout.itemAt(0).geometry();a=p.detail_title.geometry();b=p.detail_meta.geometry();c=p.ingredient_table.geometry();spacing=p.detail_layout.spacing()
        for gap in (a.top()-header.bottom()-1,b.top()-a.bottom()-1,c.top()-b.bottom()-1):self.assertGreaterEqual(gap,0);self.assertLessEqual(gap,spacing+8)
        self.assertLessEqual(c.bottom(),p.right_panel.contentsRect().bottom());self.assertNotEqual(p.steps_button.isHidden(),p.notes_preview.isHidden())
    def test_compact_geometry_all_categories_and_rows(self):
        for k in LIBRARY_TYPES:
            for row in (0,1,2,3):
                with self.subTest(category=k,row=row):self.select(k,row);self.assert_compact()
    def test_geometry_resize_fallback_and_recover(self):
        self.select(MealType.COMIDA,3);self.window.resize(1050,680);self.settle();self.page._update_detail_layout();self.settle();self.assertTrue(self.page.notes_preview.isHidden());self.assertFalse(self.page.steps_button.isHidden());self.assert_compact();self.window.resize(1440,1050);self.settle();self.select(MealType.COMIDA,1);self.assertFalse(self.page.notes_preview.isHidden());self.assert_compact();self.assertEqual(self.page.notes_preview.toPlainText(),'Mi nota.')

class MainWindowPeriod06Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc06'])
    def test_home_navigation_and_global_pantry_purchase(self):
        tmp,w=test_ui.Block02UiTests.build_window(self)
        try:
            w.service.apply(w.service.analyze(str(test_ui.FIXTURE)));w.show();w.home_page.monthly_button.click();self.app.processEvents();p=w.weekly_page
            self.assertEqual(p.period_title.text(),'HEMOS ELEGIDO MES');p.date_edit.setDate(QDate(2027,3,13));p.decide_button.click();wait_for_generation(self,p)
            self.assertIsNone(p._generation_future);p.page_buttons[3].click();self.app.processEvents();self.assertEqual(p.page_index,3)
            p.pantry_button.click();self.app.processEvents();self.assertIn('13/03/2027',w.pantry_page.subtitle.text());self.assertIn('11/04/2027',w.pantry_page.subtitle.text());w.pantry_page.back_button.click();self.assertEqual(p.page_index,3)
            p.shopping_button.click();self.app.processEvents();self.assertIn('13/03/2027',w.shopping_page.subtitle.text());self.assertIn('11/04/2027',w.shopping_page.subtitle.text());self.assertEqual(w.shopping_page.export_snapshot['period_type'],'monthly');w.shopping_page.back_button.click();self.assertEqual(p.page_index,3)
            w.show_home();w.home_page.biweekly_button.click();self.assertEqual(p.period_type,'biweekly');self.assertIsNone(p.current_plan);self.assertEqual(w.planning_service.load_active().period_type,'monthly');p.active_button.click();self.assertEqual(p.period_type,'monthly');self.assertEqual(len(p.current_plan.slots),60)
        finally:
            drain_generation(self,w.weekly_page)
            w.close();w.deleteLater();self.app.processEvents();tmp.cleanup()
