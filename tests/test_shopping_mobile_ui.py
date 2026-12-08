"""Qt integration on Windows: shared session, shopping snapshot and dialog."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from datetime import date
from unittest.mock import patch
from PySide6.QtWidgets import QApplication, QDialog
from app.mobile_transfer import MobileTransferService
from app.mobile_transfer_ui import MobileTransferDialog
from app.models import MealType
from app.shopping_export import export_list
from app.shopping_models import ShoppingList
from app.ui import ShoppingListPage
import test_ui
import test_shopping_mobile as data


class ShoppingMobileUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc04d'])
    def cleanup(self,w):w.close();w.deleteLater();self.app.processEvents()
    def test_shopping_button_and_visible_snapshot_exact(self):
        plan=data.example_plan();rows=data.example_list()
        class Service:
            def build_active_shopping_list(self):return plan,rows
        page=ShoppingListPage(Service(),test_ui.silent_logger());self.addCleanup(self.cleanup,page);page.resize(1050,680);page.show();page.enter();self.app.processEvents()
        self.assertTrue(page.send_mobile_button.isVisible());self.assertTrue(page.send_mobile_button.isEnabled());self.assertEqual(page.send_mobile_button.text(),'HEMOS ENVIADO AL MÓVIL');self.assertFalse(page.send_mobile_button.icon().isNull())
        got=[];page.mobile_requested.connect(got.append);page.send_mobile_button.click();self.assertEqual(len(got),1);self.assertEqual(got[0]['list_id'],export_list(plan,rows)['list_id'])
    def test_empty_list_disables_sending(self):
        class Service:
            def build_active_shopping_list(self):return data.example_plan(),ShoppingList(())
        p=ShoppingListPage(Service(),test_ui.silent_logger());self.addCleanup(self.cleanup,p);p.enter();self.assertFalse(p.send_mobile_button.isEnabled())
    def test_qr_shopping_only_and_reuse(self):
        now=[100.];s=MobileTransferService(host='127.0.0.1',clock=lambda:now[0]);self.addCleanup(s.close);old=s.open();now[0]+=300;p=export_list(data.example_plan(),data.example_list());d=MobileTransferDialog(s,shopping=p,app_url=data.URL);self.addCleanup(self.cleanup,d)
        self.assertEqual(d.url,old);self.assertFalse(d.qr.pixmap().isNull());self.assertIn('10:00',d.countdown.text());self.assertEqual(s.manager.status()['shopping_available'],True)
        d.show();self.app.processEvents();s.manager.shopping_received(s.manager.session.token,p['list_id'],'a'*32);d.refresh();self.assertEqual(d.result(),QDialog.DialogCode.Accepted);self.assertIn('guardado offline',d.status_label.text());self.assertEqual(s.open(),old)
    def test_main_navigation_reuses_one_controller_and_preserves_real_purchase(self):
        helper=test_ui.Block02UiTests();tmp,w=helper.build_window();self.addCleanup(tmp.cleanup);self.addCleanup(self.cleanup,w)
        w.service.apply(w.service.analyze(str(test_ui.FIXTURE)));w.planning_service.generate_and_persist(date(2026,12,7),generation_seed=123);w.show();w.show_library()
        controller=w.library_page._ensure_mobile_controller();controller.service.host='127.0.0.1';old=controller.service.open();w.show_home();w.show_weekly();w.show_shopping();self.app.processEvents()
        self.assertIs(w.shopping_page.mobile_indicator.controller,controller);self.assertTrue(w.shopping_page.mobile_indicator.isVisible());p=w.shopping_page.export_snapshot;self.assertTrue(p['items'])
        # Execute real slot, skip only modal loop by simulating close; exact dialog and server still real.
        with patch('app.shopping_export.load_app_url',return_value=data.URL),patch.object(MobileTransferDialog,'exec',return_value=QDialog.DialogCode.Rejected):w.shopping_page.send_mobile_button.click()
        self.assertIs(w.library_page.mobile_controller,controller);self.assertEqual(controller.service.open(),old);self.assertTrue(controller.service.manager.status()['shopping_available'])
        self.assertEqual(export_list(*w.shopping_service.build_active_shopping_list())['list_id'],p['list_id'])
        w.shopping_page.mobile_indicator.click();self.assertFalse(controller.service.manager.status()['active'])
