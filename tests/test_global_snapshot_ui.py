"""FIX03 global HCM1 action: actual layouts, saved plan, modal guard and recovery."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import unittest
from datetime import date
from unittest.mock import patch
from PySide6.QtCore import QPoint,QRect,Qt
from PySide6.QtWidgets import QApplication,QDialog,QPushButton,QMessageBox
from PySide6.QtTest import QTest
from app.mobile_compact import decode,expand,project
from app.mobile_compact_ui import CompactSnapshotDialog
from app.mobile_snapshot import capture
from app.peer_sync import SyncStore
from app.peer_sync_ui import SyncController
from app.peer_transport import Pairing,set_pairing,pause_pairing
from test_block08_ui import ModalWatchdog
import test_ui

class GlobalSnapshotUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc11fix03'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window()
        self.addCleanup(self.tmp.cleanup);self.addCleanup(self.cleanup)
        self.w.resize(1440,850);self.w.show();self.app.processEvents()
    def cleanup(self):
        if self.w.sync_controller:self.w.sync_controller.close()
        self.w.close();self.w.deleteLater();self.app.processEvents()
    def seed(self):
        self.w.service.apply(self.w.service.analyze(str(test_ui.FIXTURE)))
        return self.w.planning_service.generate_and_persist(date(2026,12,7),generation_seed=123)
    def attach(self,paired=False):
        store=SyncStore(self.w.repository.path)
        if paired:set_pairing(store,Pairing.generate(),creator=True);pause_pairing(store)
        self.w.sync_controller=SyncController(self.w,store);self.app.processEvents()
        return self.w.sync_controller
    def rect(self,widget,page):return QRect(widget.mapTo(page,QPoint(0,0)),widget.size())
    def verify_button(self):
        w=self.w;page=w.stack.currentWidget();b=w.snapshot_button
        self.assertTrue(b.isVisible());self.assertTrue(b.isEnabled());self.assertTrue(page.isAncestorOf(b));self.assertTrue(page.rect().contains(self.rect(b,page)))
        self.assertEqual(b.accessibleName(),'HEMOS ACTUALIZADO')
        self.assertEqual([x for x in w.findChildren(QPushButton) if x.text()=='HEMOS ACTUALIZADO'],[b])
    def test_one_global_button_local_all_pages_and_sizes(self):
        self.seed();w=self.w;c=self.attach();b=w.snapshot_button
        self.assertIsNone(c.endpoint);self.assertFalse(c.presence_panel.isVisible())
        for action in (w.show_home,w.show_weekly,lambda:w.show_period('biweekly'),lambda:w.show_period('monthly'),w.show_library,w.show_pantry,w.show_shopping):
            action();self.app.processEvents();self.verify_button();self.assertIs(w.snapshot_button,b)
            self.assertFalse(any(x.text()=='HEMOS ENVIADO AL MÓVIL' for x in w.shopping_page.findChildren(QPushButton)))
            if w.stack.currentWidget() is w.home_page:self.assertFalse(self.rect(w.home_page.sync_button,w.home_page).intersects(self.rect(b,w.home_page)))
        w.show_library();w.resize(1050,680);self.app.processEvents();self.verify_button()
        page=w.library_page
        for other in (page.import_button,page.manual_button):self.assertFalse(self.rect(b,page).intersects(self.rect(other,page)))
        w.show_weekly();w.resize(660,420);self.app.processEvents();self.verify_button();page=w.weekly_page
        self.assertFalse(self.rect(b,page).intersects(self.rect(page.lock_actions,page)))
        self.assertFalse(self.rect(b,page).intersects(self.rect(page.date_edit,page)))
        w.showMaximized();self.app.processEvents();self.verify_button();w.showNormal();self.app.processEvents();self.verify_button()
    def test_paused_presence_and_red_status_do_not_move_button(self):
        self.seed();w=self.w;c=self.attach(True);c._update_presence();p=c.presence_panel
        for action in (w.show_home,w.show_weekly,w.show_library,w.show_pantry,w.show_shopping):
            action();self.app.processEvents();self.verify_button();page=w.stack.currentWidget();self.assertTrue(p.isVisible());self.assertTrue(page.isAncestorOf(p));self.assertTrue(page.rect().contains(self.rect(p,page)));self.assertFalse(self.rect(p,page).intersects(self.rect(w.snapshot_button,page)))
            before=self.rect(w.snapshot_button,page);p.render(True,'Javi','Albi',False,False,'Pausado');self.app.processEvents();self.assertEqual(self.rect(w.snapshot_button,page),before)
        self.assertIsNone(c.endpoint);self.assertIn('#bd514a',p.dots[1].styleSheet())
    def test_global_opens_saved_plan_once_and_preserves_page(self):
        generated=self.seed();w=self.w
        # Compare persisted state before/after export, not transient generator metrics.
        plan=w.planning_service.load_active()
        self.assertIsNotNone(plan)
        self.assertEqual((plan.period_key,plan.generation_seed,plan.slots),
                         (generated.period_key,generated.generation_seed,generated.slots))
        preimages={};expected=capture(w.repository.path,item_preimages=preimages,source_label='Este PC',logger=w.logger)
        observed=[]
        def inspect(dialog):
            self.assertTrue(dialog.code.startswith('HCM1:'));self.assertEqual(decode(dialog.code),expand(project(dialog.packet,dialog.preimages)))
            self.assertEqual(dialog.packet['plan']['plan_id'],expected['plan']['plan_id']);self.assertEqual(dialog.packet['plan']['period_type'],'weekly');self.assertEqual(dialog.packet['shopping']['list_id'],expected['shopping']['list_id'])
            observed.append(dialog);w.send_snapshot_mobile();return QDialog.DialogCode.Rejected
        with patch.object(CompactSnapshotDialog,'exec',inspect):
            for action in (w.show_home,lambda:w.show_period('monthly'),w.show_library,w.show_pantry,w.show_shopping):
                action();self.app.processEvents();before=w.stack.currentWidget();week=w.weekly_page.page_index;period=w.weekly_page.period_type
                w.snapshot_button.setFocus();QTest.keyClick(w.snapshot_button,Qt.Key.Key_Space);self.app.processEvents()
                self.assertIs(w.stack.currentWidget(),before);self.assertEqual(w.weekly_page.page_index,week);self.assertEqual(w.weekly_page.period_type,period);self.assertFalse(w._snapshot_open)
        self.assertEqual(len(observed),5);self.assertEqual(w.planning_service.load_active(),plan)
    def test_no_active_plan_and_capture_error_are_safe(self):
        w=self.w
        with patch('app.ui.QMessageBox.warning') as warn,patch.object(CompactSnapshotDialog,'exec') as show:
            w.snapshot_button.click();warn.assert_called_once();self.assertIn('PLAN ACTIVO',warn.call_args.args[2]);show.assert_not_called();self.assertIs(w.stack.currentWidget(),w.home_page);self.assertFalse(w._snapshot_open)
        with patch('app.mobile_snapshot.capture',side_effect=RuntimeError('Error de captura')),patch('app.ui.QMessageBox.warning') as warn,patch.object(CompactSnapshotDialog,'exec') as show:
            w.snapshot_button.click();warn.assert_called_once();show.assert_not_called();self.assertFalse(w._snapshot_open)
    def test_unsaved_pantry_cancel_or_export_saved_only(self):
        self.seed();w=self.w;w.show_pantry();self.app.processEvents();p=w.pantry_page
        field=next(iter(p.quantity_inputs.values()));field.setText('999');self.assertTrue(p.sync_dirty)
        old=capture(w.repository.path);seen=[]
        def observe(d):seen.append(d.packet);return QDialog.DialogCode.Rejected
        with patch.object(CompactSnapshotDialog,'exec',observe),patch('app.ui.QMessageBox.question',return_value=QMessageBox.StandardButton.No):w.snapshot_button.click()
        self.assertEqual(seen,[]);self.assertTrue(p.sync_dirty);self.assertEqual(field.text(),'999')
        with patch.object(CompactSnapshotDialog,'exec',observe),patch('app.ui.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):w.snapshot_button.click()
        self.assertEqual(len(seen),1);self.assertEqual(seen[0]['pantry'],old['pantry']);self.assertEqual(seen[0]['shopping']['list_id'],old['shopping']['list_id']);self.assertTrue(p.sync_dirty);self.assertEqual(field.text(),'999');self.assertIs(w.stack.currentWidget(),p)
        # Avoid a close-time side effect from an intentionally dirty fixture.
        p.sync_dirty=False

    def test_real_modal_close_returns_to_same_screen(self):
        self.seed();w=self.w;w.show_library();self.app.processEvents();before=w.stack.currentWidget()
        def interact(d):
            self.assertTrue(d.code.startswith('HCM1:'));self.assertFalse(d.qr.pixmap().isNull());self.assertFalse(d.timer.isActive())
            w.send_snapshot_mobile()  # reentry during the actual modal must not open another dialog
            self.assertTrue(w._snapshot_open)
            d.reject()
        self.guard.run(w.snapshot_button.click,CompactSnapshotDialog,'HEMOS ACTUALIZADO',interact)
        self.app.processEvents();self.assertIs(w.stack.currentWidget(),before);self.assertFalse(w._snapshot_open);self.verify_button()
