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

from PySide6.QtCore import QDate, QLocale, Qt
from PySide6.QtWidgets import QApplication, QCalendarWidget

from app.classification import RecipeClassifier
from app.import_service import ImportService
from app.models import MealType
from app.planning_models import PlanSlot, WeeklyPlan
from app.planning_repository import SQLiteActiveWeeklyPlanRepository, SQLiteRecipeCatalogRepository
from app.planning_service import WeeklyPlanningService
from app.repository import RecipeRepository
from app.pantry_catalog import PantryCatalog
from app.shopping_repository import SQLiteActivePlanPantryRepository, SQLiteShoppingIngredientRepository
from app.shopping_service import PantryService, ShoppingApplicationService, ShoppingListService, ShoppingRequirementService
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
        active_plan_repo = SQLiteActiveWeeklyPlanRepository(db, log)
        shopping = ShoppingApplicationService(
            active_plan_repo,
            ShoppingRequirementService(SQLiteShoppingIngredientRepository(db), PantryCatalog(), log),
            PantryService(SQLiteActivePlanPantryRepository(db, log), log),
            ShoppingListService(),
            log,
        )
        window = MainWindow(repo, import_service, planning, shopping, log)
        return tmp, window

    def test_a_main_window_and_all_pages_construct(self):
        tmp, window = self.build_window()
        try:
            self.assertEqual(window.windowTitle(), "Hemos Comido — v0.1 BLOCK 04A FIX01 PC")
            self.assertEqual(window.stack.count(), 5)
            self.assertFalse(window.windowIcon().isNull())
            self.assertEqual(len(window.tables), 3)  # regresión BLOCK 01
            self.assertEqual(len(window.weekly_page.day_cards), 7)
            self.assertEqual(window.weekly_page.background_asset_path, "assets/FondoInterior.png")
            self.assertEqual(window.library_page.background_asset_path, "assets/FondoInterior.png")
            self.assertFalse(window.weekly_page._background.isNull())
            self.assertFalse(window.library_page._background.isNull())
            self.assertEqual(window.library_page.left_panel.objectName(), "InteriorPanel")
            self.assertEqual(window.library_page.right_panel.objectName(), "InteriorPanel")
            self.assertFalse(window.library_page.status.isVisible())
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
            for button in (
                home.weekly_button, home.biweekly_button, home.monthly_button,
                home.library_button, home.exit_button,
            ):
                self.assertTrue(button.icon().isNull())
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_c_weekly_calendar_and_decision_labels(self):
        tmp, window = self.build_window()
        try:
            page = window.weekly_page
            self.assertEqual(page.date_edit.displayFormat(), "dd/MM/yyyy")
            self.assertEqual(page.decide_button.text(), "HEMOS DECIDIDO")
            self.assertEqual(page.calendar_button.text(), "▾")
            self.assertEqual(page.future_actions_slot.objectName(), "FutureWeeklyActionsSlot")
            self.assertFalse(page.plan_status.isVisible())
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
            self.assertEqual(window.pantry_page.objectName(), "PantryPage")
            self.assertEqual(window.shopping_page.objectName(), "ShoppingListPage")
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_g_calendar_is_spanish_legible_and_monday_first(self):
        tmp, window = self.build_window()
        try:
            page = window.weekly_page
            calendar = page.calendar_widget
            self.assertEqual(calendar.locale().language(), QLocale.Language.Spanish)
            self.assertEqual(calendar.firstDayOfWeek(), Qt.DayOfWeek.Monday)
            self.assertEqual(
                calendar.horizontalHeaderFormat(),
                QCalendarWidget.HorizontalHeaderFormat.SingleLetterDayNames,
            )
            self.assertNotEqual(
                calendar.horizontalHeaderFormat(),
                QCalendarWidget.HorizontalHeaderFormat.NoHorizontalHeader,
            )
            self.assertEqual(
                calendar.verticalHeaderFormat(),
                QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader,
            )
            page._show_calendar_popup()
            self.assertTrue(page.calendar_popup.isVisible())
            self.assertGreaterEqual(calendar.sizeHint().width(), 250)
            self.assertGreaterEqual(calendar.sizeHint().height(), 220)
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_h_calendar_adjacent_month_dates_are_visually_muted(self):
        tmp, window = self.build_window()
        try:
            page = window.weekly_page
            calendar = page.calendar_widget
            calendar.setCurrentPage(2026, 8)
            page._refresh_calendar_formats(2026, 8)
            adjacent = calendar.dateTextFormat(QDate(2026, 9, 1))
            active = calendar.dateTextFormat(QDate(2026, 8, 31))
            self.assertEqual(adjacent.foreground().color().name().lower(), "#aaa393")
            self.assertEqual(active.foreground().style(), Qt.BrushStyle.NoBrush)
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_i_day_cards_use_symmetric_four_plus_three_layout(self):
        tmp, window = self.build_window()
        try:
            page = window.weekly_page
            self.assertEqual(page.top_row.count(), 4)
            self.assertEqual(page.bottom_row.count(), 5)
            self.assertEqual(len(page.day_cards[:4]), 4)
            self.assertEqual(len(page.day_cards[4:]), 3)
            page.resize(1440, 850)
            page._update_day_card_sizes()
            widths = {card.width() for card in page.day_cards}
            self.assertEqual(len(widths), 1)
            self.assertGreaterEqual(next(iter(widths)), 220)
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_j_day_card_has_postit_presentation_without_changing_content_contract(self):
        from app.ui import DayCard
        card = DayCard()
        try:
            card.set_day_plan(date(2026, 8, 31), "Comida prueba", "Cena prueba")
            self.assertEqual(card.objectName(), "DayCard")
            self.assertEqual(card.tape.objectName(), "Tape")
            self.assertEqual(card.day_label.text(), "LUNES")
            self.assertEqual(card.date_label.text(), "31/08/2026")
            self.assertEqual(card.comida_label.text(), "Comida prueba")
            self.assertEqual(card.cena_label.text(), "Cena prueba")
        finally:
            card.close(); card.deleteLater(); self.app.processEvents()

    def test_k_block03_actions_exist_and_are_only_visible_with_active_plan(self):
        tmp, window = self.build_window()
        try:
            page = window.weekly_page
            self.assertEqual(page.pantry_button.text(), "HEMOS ALMACENADO")
            self.assertEqual(page.shopping_button.text(), "HEMOS COMPRADO")
            page.enter()
            self.assertTrue(page.future_actions_slot.isHidden())
            fake = FakePlanningService(simple_plan())
            from app.ui import WeeklyPage
            active_page = WeeklyPage(fake, silent_logger())
            try:
                active_page.enter()
                self.assertFalse(active_page.future_actions_slot.isHidden())
            finally:
                active_page.close(); active_page.deleteLater(); self.app.processEvents()
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_l_pantry_and_shopping_pages_render_from_real_active_plan(self):
        tmp, window = self.build_window()
        try:
            analysis = window.service.analyze(str(FIXTURE))
            window.service.apply(analysis)
            comida = [r["id"] for r in window.repository.list_recipes(MealType.COMIDA)][:7]
            cena = [r["id"] for r in window.repository.list_recipes(MealType.CENA)][:7]
            slots = []
            for day in range(7):
                d = date(2026, 8, 31) + timedelta(days=day)
                slots.append(PlanSlot(day, d, MealType.COMIDA, comida[day], f"C{day}"))
                slots.append(PlanSlot(day, d, MealType.CENA, cena[day], f"D{day}"))
            plan = WeeklyPlan(date(2026, 8, 31), 987, tuple(slots))
            SQLiteActiveWeeklyPlanRepository(window.repository.path, silent_logger()).replace_active(plan)

            window.show_weekly()
            self.assertFalse(window.weekly_page.future_actions_slot.isHidden())
            window.show_pantry()
            self.assertIs(window.stack.currentWidget(), window.pantry_page)
            self.assertGreater(len(window.pantry_page.requirements), 0)
            window.show_shopping()
            self.assertIs(window.stack.currentWidget(), window.shopping_page)
            self.assertIn("31/08/2026", window.shopping_page.subtitle.text())
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()


    def test_m_block03_fix01_uses_final_save_and_reset_button_names(self):
        tmp, window = self.build_window()
        try:
            page = window.pantry_page
            self.assertEqual(page.save_button.text(), "HEMOS GUARDADO")
            self.assertEqual(page.save_button.accessibleName(), "HEMOS GUARDADO")
            self.assertEqual(page.reset_button.text(), "HEMOS RECULADO")
            self.assertEqual(page.reset_button.accessibleName(), "HEMOS RECULADO")
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

    def test_n_block03_fix01_pantry_and_shopping_panels_remain_responsive(self):
        tmp, window = self.build_window()
        try:
            self.assertTrue(window.pantry_page.scroll.widgetResizable())
            self.assertTrue(window.shopping_page.scroll.widgetResizable())
            self.assertEqual(window.pantry_page.background_asset_path, "assets/FondoInterior.png")
            self.assertEqual(window.shopping_page.background_asset_path, "assets/FondoInterior.png")
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()


    def test_o_dulces_tab_and_recipe_actions_selection(self):
        from app.recipe_extraction import identify_recipe, reviewed_recipe, analyze_recipes
        from unittest.mock import patch
        tmp, window = self.build_window()
        try:
            page=window.library_page; self.assertEqual(page.tabs.count(),3); self.assertFalse(page.edit_button.isEnabled()); self.assertFalse(page.delete_button.isEnabled())
            draft=identify_recipe('Galletas\nIngredientes\nHarina: 200 g\nPreparación\nMezclar.','prueba',MealType.DULCES)
            window.service.apply(analyze_recipes(window.service,[reviewed_recipe(draft)])); page.refresh_library(); page.tabs.setCurrentIndex(2); page.tables[MealType.DULCES].selectRow(0); self.app.processEvents()
            self.assertEqual(page.tabs.tabText(2),'DULCES (1)'); self.assertTrue(page.edit_button.isEnabled()); self.assertTrue(page.delete_button.isEnabled()); self.assertIn('Kcal no disponibles',page.detail_meta.text()); self.assertEqual(page.notes_preview.toPlainText(),'Mezclar.')
            rid=page.selected_recipe_id()
            from PySide6.QtWidgets import QMessageBox
            with patch.object(QMessageBox,'exec',return_value=QMessageBox.StandardButton.No): page.delete_selected()
            self.assertIsNotNone(window.repository.get_recipe(rid)); page.tabs.setCurrentIndex(0); self.assertFalse(page.edit_button.isEnabled()); self.assertFalse(page.delete_button.isEnabled())
        finally:
            window.close(); window.deleteLater(); self.app.processEvents(); tmp.cleanup()

if __name__ == "__main__":
    unittest.main(verbosity=2)
