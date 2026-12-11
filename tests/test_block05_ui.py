"""Real Windows Qt controls using the actual repository and planning service."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile,unittest,logging,sys
from datetime import timedelta
from pathlib import Path
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QApplication
from app.dialogs import QMessageBox
from unittest.mock import patch
from app.ui import WeeklyPage
from app.models import MealType
from app.shopping_models import PantryEntry, RequirementKind
from app.shopping_export import export_list
from test_block05 import create_context, START
from test_block08_ui import ModalWatchdog
from decimal import Decimal

C,D=MealType.COMIDA,MealType.CENA
class Block05UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc05'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'db.sqlite3';self.repo,self.plans,self.pantry,self.shopping,self.service,self.pools=create_context(self.db)
        # Preserve the original traceback logged by generate_week() before its modal.
        handler=logging.StreamHandler(sys.stderr);handler.setLevel(logging.ERROR)
        self.service.logger.addHandler(handler);self.addCleanup(self.service.logger.removeHandler,handler)
        self.page=WeeklyPage(self.service,self.service.logger);self.addCleanup(self.cleanup_page);self.page.resize(1440,850);self.page.show();self.page.enter();self.settle()
    def settle(self):
        for _ in range(5):self.app.processEvents()
    def cleanup_page(self):self.page.close();self.page.deleteLater();self.settle()
    def test_controls_count_and_initial_state(self):
        self.assertEqual(sum(len(c.lock_buttons) for c in self.page.day_cards),14);self.assertEqual(sum(len(c.refresh_buttons) for c in self.page.day_cards),14)
        for c in self.page.day_cards:
            for k in (C,D):self.assertFalse(c.lock_buttons[k].isChecked());self.assertTrue(c.refresh_buttons[k].isEnabled());self.assertFalse(c.lock_buttons[k].icon().isNull());self.assertFalse(c.refresh_buttons[k].icon().isNull())
        self.assertEqual(self.page.lock_count.text(),'0 de 14 recetas bloqueadas')
    def test_independent_comida_cena_lock_and_unlock(self):
        card=self.page.day_cards[0];old=card.lock_buttons[C].icon().cacheKey();card.lock_buttons[C].click();self.assertTrue(card.lock_buttons[C].isChecked());self.assertNotEqual(card.lock_buttons[C].icon().cacheKey(),old);self.assertFalse(card.refresh_buttons[C].isEnabled());self.assertTrue(card.refresh_buttons[D].isEnabled());self.assertEqual(card.refresh_buttons[C].toolTip(),'Receta bloqueada');self.assertEqual(self.page.lock_count.text(),'1 de 14 recetas bloqueadas');card.lock_buttons[D].click();self.assertEqual(self.page.lock_count.text(),'2 de 14 recetas bloqueadas');card.lock_buttons[C].click();self.assertTrue(card.refresh_buttons[C].isEnabled());self.assertFalse(card.refresh_buttons[D].isEnabled())
    def test_bulk_lock_unlock_and_decide_disabled(self):
        before=self.plans.load_active();self.page.lock_all_button.click();self.assertEqual(self.page.lock_count.text(),'14 de 14 recetas bloqueadas');self.assertFalse(self.page.decide_button.isEnabled());self.assertFalse(self.page.lock_all_button.isEnabled());self.assertTrue(all(not b.isEnabled() for c in self.page.day_cards for b in c.refresh_buttons.values()));self.assertEqual([s.recipe_id for s in before.slots],[s.recipe_id for s in self.plans.load_active().slots]);self.page.unlock_all_button.click();self.assertTrue(self.page.decide_button.isEnabled());self.assertEqual(self.plans.load_active(),before)
    def test_reopening_restores_candados(self):
        self.page.day_cards[2].lock_buttons[D].click();self.page.hide();self.page.show();self.page.enter();self.settle();self.assertTrue(self.page.day_cards[2].lock_buttons[D].isChecked());self.assertFalse(self.page.day_cards[2].refresh_buttons[D].isEnabled());self.assertEqual(self.page.lock_count.text(),'1 de 14 recetas bloqueadas')
    def test_refresh_updates_one_label_and_persisted_slot(self):
        card=self.page.day_cards[0];card.lock_buttons[D].click();before=self.plans.load_active();widgets=tuple(self.page.day_cards);card.refresh_buttons[C].click();after=self.plans.load_active();self.assertNotEqual(before.slots[0].recipe_id,after.slots[0].recipe_id);self.assertEqual(before.slots[1:],after.slots[1:]);self.assertEqual(card.comida_label.text(),after.slots[0].recipe_name);self.assertEqual(tuple(self.page.day_cards),widgets);self.assertTrue(card.lock_buttons[D].isChecked())
    def test_refresh_cena_independent(self):
        card=self.page.day_cards[0];card.lock_buttons[C].click();before=self.plans.load_active();card.refresh_buttons[D].click();after=self.plans.load_active();self.assertNotEqual(before.slots[1].recipe_id,after.slots[1].recipe_id);self.assertEqual(before.slots[0],after.slots[0]);self.assertEqual(before.slots[2:],after.slots[2:]);self.assertEqual(card.cena_label.text(),after.slots[1].recipe_name)
    def test_date_provisional_buttons_operate_actual_slots(self):
        self.page.date_edit.setDate(QDate(2026,12,10));before=self.plans.load_active();self.assertEqual(self.plans.load_active(),before);self.page.day_cards[0].lock_buttons[C].click();self.assertTrue(self.plans.load_active().slots[0].is_locked);self.assertEqual(self.plans.load_active().slots[0].slot_date,START);self.assertEqual(self.page.date_edit.date(),QDate(2026,12,10));self.assertIn('08/12/2026',self.page.helper_message.text())
    def test_partial_regeneration_with_fixed_slots(self):
        self.page.day_cards[0].lock_buttons[C].click();self.page.day_cards[3].lock_buttons[D].click();old=self.plans.load_active();self.page.decide_button.click();new=self.plans.load_active();self.assertEqual([s for s in new.slots if s.is_locked],[s for s in old.slots if s.is_locked]);self.assertEqual(self.page.lock_count.text(),'2 de 14 recetas bloqueadas')
    def test_regeneration_error_modal_is_reported_without_hanging(self):
        # Deliberately trigger the original failure path, not a successful action.
        self.page.day_cards[0].lock_buttons[C].click()
        before=self.plans.load_active()
        with patch.object(self.service,'generate_and_persist',side_effect=ValueError('Catálogo de prueba inválido')):
            with self.assertLogs(self.service.logger,level='ERROR') as logs:
                self.page.decide_button.click()
        self.assertEqual(len(self.guard.errors),1)
        with self.assertRaisesRegex(AssertionError,'(?s)HEMOS DECIDIDO.*Catálogo de prueba inválido'):
            self.guard.assert_clean()
        self.assertTrue(any(record.exc_info and isinstance(record.exc_info[1],ValueError) for record in logs.records))
        self.assertEqual(self.plans.load_active(),before)
        self.assertFalse(self.page._editing_plan)
        # Consume only the verified intentional diagnostic.
        self.guard.errors.clear()
    def test_new_period_after_all_locked(self):
        self.page.lock_all_button.click();self.page.date_edit.setDate(QDate(2026,12,10));self.assertTrue(self.page.decide_button.isEnabled());self.page.decide_button.click();self.assertEqual(self.plans.load_active().start_date,START+timedelta(days=2));self.assertFalse(any(s.is_locked for s in self.plans.load_active().slots));self.assertEqual(self.page.lock_count.text(),'0 de 14 recetas bloqueadas')
    def test_failure_reverts_button_to_persisted_state(self):
        card=self.page.day_cards[0]
        with patch.object(self.service,'set_locked',side_effect=RuntimeError('test')),patch.object(QMessageBox,'warning') as warning:card.lock_buttons[C].click()
        self.assertTrue(warning.called);self.assertFalse(card.lock_buttons[C].isChecked());self.assertTrue(card.refresh_buttons[C].isEnabled());self.assertFalse(self.plans.load_active().slots[0].is_locked)
    def test_geometry_controls_and_long_labels(self):
        for card in self.page.day_cards:card.comida_label.setText('Pasta de lentejas con lomo de cerdo al romero y verduras asadas con patatas');card.cena_label.setText('Tortilla de calabacín y ensalada de tomate cherry')
        for width,height in ((1920,1080),(1536,864),(1280,720),(1600,900),(1067,600),(1366,768),(1093,614),(911,512),(720,430)):
            with self.subTest(width=width,height=height):
                self.page.resize(width,height);self.settle();self.page._update_day_card_sizes();self.settle()
                for card in self.page.day_cards:
                    self.assertTrue(self.page.cards_canvas.rect().contains(card.geometry()))
                    for k,label in ((C,card.comida_label),(D,card.cena_label)):
                        lock,refresh=card.lock_buttons[k],card.refresh_buttons[k]
                        self.assertTrue(card.rect().contains(lock.geometry()));self.assertTrue(card.rect().contains(refresh.geometry()));self.assertFalse(lock.geometry().intersects(refresh.geometry()));self.assertGreaterEqual(label.height(),label.heightForWidth(label.width()))
                self.assertEqual(self.page.cards_scroll.horizontalScrollBar().maximum(),0)
        self.page.resize(1440,850);self.settle();self.assertEqual(self.page._card_columns,4)
    def test_lock_does_not_change_qr_purchase_identity(self):
        self.shopping.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('5'),unit='unidades')]);old=export_list(*self.shopping.build_active_shopping_list());self.page.day_cards[0].lock_buttons[C].click();new=export_list(*self.shopping.build_active_shopping_list());self.assertEqual(old['list_id'],new['list_id']);self.page.day_cards[0].lock_buttons[C].click();self.page.day_cards[0].refresh_buttons[C].click();changed=export_list(*self.shopping.build_active_shopping_list());self.assertNotEqual(new['list_id'],changed['list_id']);self.assertEqual(self.pantry.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal('5'))
    def test_real_main_window_send_after_individual_change_and_partial_regeneration(self):
        import test_ui
        from app.shopping_qr_ui import ShoppingQRDialog
        from app.shopping_qr import encode_single
        from PySide6.QtWidgets import QDialog
        from test_shopping_qr import SingleQRTests
        tmp,w=test_ui.Block02UiTests().build_window();self.addCleanup(tmp.cleanup)
        def close():w.close();w.deleteLater();self.settle()
        self.addCleanup(close);w.service.apply(w.service.analyze(str(test_ui.FIXTURE)))
        w.planning_service.generate_and_persist(START,123);w.show();w.show_weekly();self.settle()
        page=w.weekly_page;page.day_cards[0].lock_buttons[D].click()
        before=export_list(*w.shopping_service.build_active_shopping_list());page.day_cards[0].refresh_buttons[C].click()
        self.assertNotEqual(export_list(*w.shopping_service.build_active_shopping_list())['list_id'],before['list_id'])
        page.decide_button.click();self.assertTrue(w.planning_service.load_active().slots[1].is_locked)
        w.show_shopping();self.settle();captured=[]
        def observe(d):captured.append((d.payload,d.frame));return QDialog.DialogCode.Rejected
        with patch.object(ShoppingQRDialog,'exec',observe),patch.object(w.library_page,'_ensure_mobile_controller',side_effect=AssertionError('unexpected recipe session')):
            w.shopping_page.send_mobile_button.click()
        self.assertEqual(len(captured),1);payload,frame=captured[0];plan,rows=w.shopping_service.build_active_shopping_list()
        self.assertEqual(payload['list_id'],export_list(plan,rows)['list_id']);self.assertEqual(frame,encode_single(payload,[i.key for i in rows.items]));self.assertEqual(SingleQRTests().decode(frame),payload)
    def test_rapid_sequential_refresh_reads_current_slot(self):
        card=self.page.day_cards[0];ids=[self.plans.load_active().slots[0].recipe_id]
        for _ in range(5):
            card.refresh_buttons[C].click();current=self.plans.load_active();ids.append(current.slots[0].recipe_id);self.assertEqual(card.comida_label.text(),current.slots[0].recipe_name)
        self.assertTrue(all(a!=b for a,b in zip(ids,ids[1:])));self.assertGreaterEqual(len(set(ids)),3)
