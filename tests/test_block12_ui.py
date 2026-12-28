"""Real Qt interactions for the new controls; no native Windows claim."""
import os,unittest
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication,QDialog
from app.ui import ManualPlanDialog
from app.dialogs import QMessageBox
from test_block08_ui import ModalWatchdog
from test_block12 import setup,C,N,START
import test_ui

class Block12UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(["hc12"])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window()
        setup(self.w.repository.path)
        self.w.resize(1440,850);self.w.show();self.w.show_weekly();self.app.processEvents()
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def test_pencil_cancel_filter_confirm_and_lock(self):
        page=self.w.weekly_page;card=page.day_cards[0]
        self.assertFalse(card.manual_buttons[C].icon().isNull())
        card.lock_buttons[C].click();self.assertFalse(card.manual_buttons[C].isEnabled())
        card.lock_buttons[C].click();self.assertTrue(card.manual_buttons[C].isEnabled())
        before=self.w.planning_service.load_active()
        def cancel(d):
            self.assertEqual(d.table.rowCount(),3)
            d.category.setCurrentText("COMIDA Y CENA");self.assertEqual(d.table.rowCount(),2)
            d.search.setText("tortilla");self.assertEqual(d.table.rowCount(),1)
            d.reject()
        self.guard.run(card.manual_buttons[C].click,ManualPlanDialog,"EDITAR MENÚ",cancel)
        self.assertEqual(self.w.planning_service.load_active(),before)
        def confirm(d):
            d.search.setText("lasana");self.assertEqual(d.table.rowCount(),1);d.table.selectRow(0);d.confirm.click()
        self.guard.run(card.manual_buttons[C].click,ManualPlanDialog,"EDITAR MENÚ",confirm)
        after=self.w.planning_service.load_active()
        self.assertEqual(after.slots[0].recipe_name,"Lasaña de carne")
        self.assertEqual(after.slots[1:],before.slots[1:])
    def test_rations_initial_step_revisit_and_ingredients(self):
        self.w.show_pantry();p=self.w.pantry_page;self.app.processEvents()
        self.assertEqual(p.step,"rations");self.assertEqual(len(p.ration_inputs),14)
        plan=self.w.planning_service.load_active();self.w.shopping_service.freezer().set_balance(plan.slots[0].recipe_id,2)
        p.enter()
        combo=p.ration_inputs[(START,C)];self.assertEqual(combo.currentText(),"2")
        combo.setCurrentIndex(combo.findData(2));combo.activated.emit(combo.findData(2));self.assertEqual(p.ration_inputs[(START,N)].currentText(),"0")
        self.assertEqual(self.w.planning_service.load_active().slots[0].covered_rations,0)
        p.ingredients_button.click();self.assertEqual(p.step,"ingredients")
        self.assertTrue(p.quantity_inputs)
        self.guard.run(p.save_button.click,QMessageBox,"HEMOS ALMACENADO",lambda d:d.button(QMessageBox.StandardButton.Ok).click())
        self.assertEqual(self.w.planning_service.load_active().slots[0].covered_rations,2)
        p.rations_button.click();self.assertEqual(p.ration_inputs[(START,C)].currentText(),"2")
        self.w.show_home();self.w.show_pantry();self.assertEqual(p.ration_inputs[(START,C)].currentText(),"2")
        self.assertTrue(self.w.snapshot_button.isEnabled())
    def test_monthly_ration_rows_and_manual_controls_all_pages(self):
        # Extend the same catalogue by constructing another valid period.
        from app.planning_models import WeeklyPlan,PlanSlot
        from datetime import timedelta
        plans=self.w.shopping_service.active_plan_repository
        old=plans.load_active();a,b=old.slots[:2]
        slots=tuple(PlanSlot(i,START+timedelta(days=i),s.meal_type,s.recipe_id,s.recipe_name) for i in range(30) for s in (a,b))
        plans.replace_active(WeeklyPlan(START,123,slots,period_type="monthly"))
        self.w.show_period("monthly");self.app.processEvents()
        self.assertTrue(self.w.weekly_page.day_cards[0].manual_buttons[C].isEnabled())
        self.w.show_pantry();self.assertEqual(len(self.w.pantry_page.ration_inputs),60)

if __name__=="__main__":unittest.main()
