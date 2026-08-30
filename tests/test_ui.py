from __future__ import annotations

import logging
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication

from app.classification import RecipeClassifier
from app.import_service import ImportService
from app.models import MealType
from app.planning_models import PlanSlot, WeeklyPlan
from app.planning_repository import SQLiteActiveWeeklyPlanRepository, SQLiteRecipeCatalogRepository
from app.planning_service import WeeklyPlanningService
from app.repository import RecipeRepository
from app.scoring import WeekScorer
from app.ui import MainWindow
from app.weekly_generator import GeneratorConfig, WeeklyPlanGenerator

FIXTURE = ROOT / "TEST_DATA" / "recetas_aprobadas.xlsx"


def silent_logger():
    log = logging.getLogger("test_hemos_ui_block02")
    log.handlers.clear()
    log.addHandler(logging.NullHandler())
    log.setLevel(logging.DEBUG)
    return log


class FakePlanningService:
    def __init__(self, active=None):
        self.active = active
        self.generate_calls = []
        self.load_calls = 0

    def load_active(self):
        self.load_calls += 1
        return self.active

    def generate_and_persist(self, start_date, generation_seed=None):
        self.generate_calls.append(start_date)
        return self.active


def simple_plan(start=date(2026, 8, 31), seed=123):
    slots = []
    for day in range(7):
        d = start + timedelta(days=day)
        slots.append(PlanSlot(day, d, MealType.COMIDA, day + 1, f"Comida {day+1}"))
        slots.append(PlanSlot(day, d, MealType.CENA, day + 101, f"Cena {day+1}"))
    return WeeklyPlan(start, seed, tuple(slots))


class Block02UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["hemos-comido-ui-test"])

    def build_window(self):
        tmp = tempfile.TemporaryDirectory()
        db = Path(tmp.name) / "hemos.sqlite3"
        log = silent_logger()
        repo = RecipeRepository(db, log)
        import_service = ImportService(repo, log)
        planning = WeeklyPlanningService(
            SQLiteRecipeCatalogRepository(db),
            SQLiteActiveWeeklyPlanRepository(db, log),
            RecipeClassifier(),
            WeeklyPlanGenerator(WeekScorer(), GeneratorConfig(candidate_count=30, elite_fraction=0.1)),
            log,
        )
        window = MainWindow(repo, import_service, planning, log)
        return tmp, window

    def test_a_main_window_and_all_pages_construct(self):
        tmp, window = self.build_window()
        try:
            self.assertEqual(window.windowTitle(), "Hemos Comido — v0.1 BLOCK 02 BUILD 01")
            self.assertEqual(window.stack.count(), 3)
            self.assertEqual(len(window.tables), 2)  # regresión BLOCK 01
            self.assertEqual(len(window.weekly_page.day_cards), 7)
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_b_home_uses_final_button_names_and_disabled_future_modes(self):
        tmp, window = self.build_window()
        try:
            home = window.home_page
            self.assertEqual(home.weekly_button.text(), "SEMANAL")
            self.assertEqual(home.biweekly_button.text(), "BISEMANAL")
            self.assertEqual(home.monthly_button.text(), "MENSUAL")
            self.assertEqual(home.library_button.text(), "HEMOS PENSADO")
            self.assertEqual(home.exit_button.text(), "HEMOS ACABADO")
            self.assertTrue(home.weekly_button.isEnabled())
            self.assertFalse(home.biweekly_button.isEnabled())
            self.assertFalse(home.monthly_button.isEnabled())
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_c_weekly_calendar_and_decision_labels(self):
        tmp, window = self.build_window()
        try:
            page = window.weekly_page
            self.assertEqual(page.date_edit.displayFormat(), "dd/MM/yyyy")
            self.assertTrue(page.date_edit.calendarPopup())
            self.assertEqual(page.decide_button.text(), "HEMOS DECIDIDO")
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_d_active_plan_is_rendered_without_generation(self):
        from app.ui import WeeklyPage
        fake = FakePlanningService(simple_plan())
        page = WeeklyPage(fake, silent_logger())
        try:
            page.enter()
            self.assertEqual(fake.load_calls, 1)
            self.assertEqual(fake.generate_calls, [])
            self.assertEqual(page.date_edit.date(), QDate(2026, 8, 31))
            self.assertEqual(page.day_cards[0].day_label.text(), "LUNES")
            self.assertEqual(page.day_cards[0].date_label.text(), "31/08/2026")
            self.assertEqual(page.day_cards[6].date_label.text(), "06/09/2026")
        finally:
            page.close(); page.deleteLater(); self.app.processEvents()

    def test_e_changing_selector_does_not_generate_or_change_cards(self):
        from app.ui import WeeklyPage
        fake = FakePlanningService(simple_plan())
        page = WeeklyPage(fake, silent_logger())
        try:
            page.enter()
            old_first = page.day_cards[0].date_label.text()
            page.date_edit.setDate(QDate(2026, 9, 3))
            self.app.processEvents()
            self.assertEqual(fake.generate_calls, [])
            self.assertEqual(page.day_cards[0].date_label.text(), old_first)
            self.assertEqual(fake.active.start_date, date(2026, 8, 31))
        finally:
            page.close(); page.deleteLater(); self.app.processEvents()

    def test_f_navigation_home_weekly_library_home(self):
        tmp, window = self.build_window()
        try:
            self.assertIs(window.stack.currentWidget(), window.home_page)
            window.show_weekly()
            self.assertIs(window.stack.currentWidget(), window.weekly_page)
            window.show_home()
            self.assertIs(window.stack.currentWidget(), window.home_page)
            window.show_library()
            self.assertIs(window.stack.currentWidget(), window.library_page)
            window.show_home()
            self.assertIs(window.stack.currentWidget(), window.home_page)
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
