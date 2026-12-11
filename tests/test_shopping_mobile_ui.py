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
        self.assertIsNone(w.shopping_page.mobile_indicator);p=w.shopping_page.export_snapshot;self.assertTrue(p['items'])
        from app.shopping_qr_ui import ShoppingQRDialog
        before=controller.service.manager.status().copy()
        with patch.object(ShoppingQRDialog,'exec',return_value=QDialog.DialogCode.Rejected):w.shopping_page.send_mobile_button.click()
        self.assertIs(w.library_page.mobile_controller,controller);self.assertEqual(controller.service.open(),old)
        self.assertEqual(controller.service.manager.status()['shopping_available'],before['shopping_available'])
        self.assertEqual(export_list(*w.shopping_service.build_active_shopping_list())['list_id'],p['list_id'])
        self.assertTrue(controller.service.manager.status()['active'])
    def test_optical_dialog_single_and_sequence(self):
        # Same test slot: the production contract now requires a single static QR.
        from app.shopping_qr_ui import ShoppingQRDialog
        for size in (3,40,100):
            rows=data.example_list(size)
            d=ShoppingQRDialog(export_list(data.example_plan(),rows),item_keys=[i.key for i in rows.items]);self.addCleanup(self.cleanup,d);d.show();self.app.processEvents()
            self.assertFalse(d.qr.pixmap().isNull());self.assertEqual(d.qr.pixmap().width()%len(d.matrix),0)
            self.assertTrue(d.frame.startswith('HCQ2:'));self.assertFalse(hasattr(d,'timer'));self.assertFalse(hasattr(d,'frames'));d.accept()
    def test_click_refreshes_visible_snapshot(self):
        plan=data.example_plan()
        class Service:
            rows=data.example_list(3)
            def build_active_shopping_list(self):return plan,self.rows
        service=Service();page=ShoppingListPage(service,test_ui.silent_logger());self.addCleanup(self.cleanup,page);page.enter();service.rows=data.example_list(4)
        got=[];page.mobile_requested.connect(got.append);page.send_mobile_button.click();self.assertEqual(len(got[0]['items']),4);self.assertEqual(page.export_item_keys,tuple(i.key for i in service.rows.items));self.assertEqual(page.export_snapshot['list_id'],got[0]['list_id'])

    def test_capacity_fallback_keeps_full_json_and_close(self):
        from app.shopping_qr_ui import ShoppingQRDialog
        from app.shopping_qr import SingleQRCapacityError
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        rows=data.example_list(30);payload=export_list(data.example_plan(),rows)
        with patch('app.shopping_qr_ui.encode_single',side_effect=SingleQRCapacityError('too big')):
            d=ShoppingQRDialog(payload,item_keys=[i.key for i in rows.items])
        self.addCleanup(self.cleanup,d);d.show();self.app.processEvents()
        self.assertIsNone(d.frame);self.assertTrue(d.qr.isHidden());self.assertTrue(d.save_button.isEnabled())
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'lista.json'
            with patch('app.shopping_qr_ui.QFileDialog.getSaveFileName',return_value=(str(path),'JSON (*.json)')):d.save_button.click()
            self.assertEqual(json.loads(path.read_bytes()),payload)
        d.close_button.click();self.assertEqual(d.result(),QDialog.DialogCode.Accepted)

    def test_qr_render_stays_square_and_integer_when_resized(self):
        from app.shopping_qr_ui import ShoppingQRDialog
        rows=data.example_list(100);d=ShoppingQRDialog(export_list(data.example_plan(),rows),item_keys=[i.key for i in rows.items]);self.addCleanup(self.cleanup,d);d.show();self.app.processEvents()
        for size in [(500,500),(680,620)]:
            d.resize(*size);self.app.processEvents();d.render_frame()
            pix=d.qr.pixmap();self.assertFalse(pix.isNull());self.assertEqual(pix.width(),pix.height());self.assertEqual(pix.width()%len(d.matrix),0)
            self.assertLessEqual(pix.width()/pix.devicePixelRatioF(),min(d.qr.width(),d.qr.height())+0.01)
            im=pix.toImage();self.assertEqual(im.pixelColor(0,0).name(),'#ffffff');s=pix.width()//len(d.matrix);self.assertEqual(im.pixelColor(4*s,4*s).name(),'#000000')

    def test_real_send_no_recipe_session_and_updated_pantry_snapshot(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from app.shopping_qr_ui import ShoppingQRDialog
        from app.shopping_qr import encode_single
        from app.shopping_models import PantryEntry, RequirementKind
        helper=test_ui.Block02UiTests();tmp,w=helper.build_window();self.addCleanup(tmp.cleanup);self.addCleanup(self.cleanup,w)
        w.service.apply(w.service.analyze(str(test_ui.FIXTURE)));w.planning_service.generate_and_persist(date(2026,12,7),generation_seed=123);w.show();w.show_shopping();self.app.processEvents()
        from test_shopping import add_qualitative_pantry
        # All existing recipes are in the test DB; use a slot actually chosen by the active plan.
        active,_,_=w.shopping_service.load_active_context()
        add_qualitative_pantry(Path(tmp.name)/'hemos.sqlite3',active.slots[0].recipe_id)
        w.shopping_page.enter()
        original=w.shopping_page.export_snapshot
        _,reqs,_=w.shopping_service.load_active_context();a,b=[x for x in reqs if x.kind==RequirementKind.QUANTIFIED and x.required_quantity>0][:2];pantry=next(x for x in reqs if x.kind==RequirementKind.PANTRY)
        w.shopping_service.save_pantry((PantryEntry(a.key,a.kind,a.required_quantity,unit=a.unit),PantryEntry(b.key,b.kind,b.required_quantity/2,unit=b.unit),PantryEntry(pantry.key,pantry.kind,have=True)))
        def snapshot():
            with closing(sqlite3.connect(Path(tmp.name)/'hemos.sqlite3')) as c:return tuple(c.iterdump())
        before=snapshot();captured=[]
        def observe(d):
            captured.append((d.payload,d.frame));return QDialog.DialogCode.Rejected
        with patch.object(ShoppingQRDialog,'exec',observe),patch.object(w.library_page,'_ensure_mobile_controller',side_effect=AssertionError('unexpected session')):
            w.shopping_page.send_mobile_button.click()
        self.assertEqual(len(captured),1);payload,frame=captured[0];plan,rows=w.shopping_service.build_active_shopping_list()
        self.assertEqual(payload['list_id'],export_list(plan,rows)['list_id']);self.assertNotEqual(payload['list_id'],original['list_id']);self.assertEqual(frame,encode_single(payload,[i.key for i in rows.items]))
        self.assertIsNone(w.library_page.mobile_controller);self.assertEqual(before,snapshot())
