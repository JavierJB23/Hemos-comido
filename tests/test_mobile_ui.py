import io
import os
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QDialog
from app.dialogs import QMessageBox
from PySide6.QtCore import QTimer
from app.import_review_ui import SourceChoiceDialog
from app.mobile_transfer import MobileTransferService
from app.mobile_transfer_ui import MobileTransferDialog, DesktopSessionController, SessionIndicator


class MobileUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(['hc-mobile-test'])
    def setUp(self):
        self.now=100.0
        self.service=MobileTransferService(host='127.0.0.1',clock=lambda:self.now)
        self.addCleanup(self.service.close)
    def test_mobile_source_button_works(self):
        dialog=SourceChoiceDialog()
        try:
            self.assertTrue(dialog.mobile_button.isEnabled()); dialog.mobile_button.click()
            self.assertEqual(dialog.source,'mobile'); self.assertEqual(dialog.result(),QDialog.DialogCode.Accepted)
        finally: dialog.deleteLater(); self.app.processEvents()
    def test_qr_dialog_closing_and_reopening_reuses_session(self):
        d=MobileTransferDialog(self.service)
        try:
            self.assertFalse(d.qr.pixmap().isNull()); self.assertIn('15:00',d.countdown.text()); url=d.url
            d.show(); self.app.processEvents(); d.reject()
        finally: d.deleteLater(); self.app.processEvents()
        self.now+=120
        d=MobileTransferDialog(self.service)
        try:
            self.assertEqual(d.url,url); self.assertIn('13:00',d.countdown.text()); self.assertFalse(d.qr.pixmap().isNull())
        finally: d.reject(); d.deleteLater(); self.app.processEvents()
    def test_expiry_and_new_session_visible(self):
        d=MobileTransferDialog(self.service)
        try:
            old=d.url; self.now+=900; d.refresh()
            self.assertIn('caducada',d.status_label.text()); self.assertFalse(d.new_button.isHidden())
            d.new_button.click(); self.assertNotEqual(d.url,old); self.assertIn('15:00',d.countdown.text())
        finally: d.reject(); d.deleteLater(); self.app.processEvents()
    def test_review_only_after_valid_batch_and_close_preserves_files(self):
        d=MobileTransferDialog(self.service)
        seen=[]; controller=DesktopSessionController(self.service,lambda paths,partial: seen.append((paths,partial)))
        controller.timer.stop(); controller.dialog=d
        try:
            m=self.service.manager; t=m.session.token; body=b'Patata: 100 g'
            b=m.begin(t,1,len(body)); p=m.receive(t,b,'receta.txt',len(body),io.BytesIO(body).read)
            controller.tick(); self.assertFalse(seen); self.assertTrue(p.exists())
            m.finish(t,b); d.setModal(True); d.show(); self.app.processEvents()
            controller.tick(); self.assertFalse(d.isVisible()); self.assertFalse(seen)
            controller.dialog=None; controller.tick(); self.app.processEvents(); controller.tick()
            self.assertEqual(seen,[((p,),False)]); self.assertFalse(p.exists()); m.authorize(t)
        finally: controller.stop(); d.reject(); d.deleteLater(); controller.deleteLater(); self.app.processEvents()
    def test_end_session_confirmation_invalidates_only_when_confirmed(self):
        d=MobileTransferDialog(self.service)
        try:
            token=self.service.manager.session.token
            self.service.manager.begin(token,1,1)
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No): d.end_session()
            self.service.manager.authorize(token)
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes): d.end_session()
            self.assertIsNone(self.service.manager.session)
        finally: d.reject(); d.deleteLater(); self.app.processEvents()

    def test_desktop_indicator_survives_qr_close_and_disconnects(self):
        c=DesktopSessionController(self.service,lambda paths,partial:None); c.timer.stop()
        indicator=SessionIndicator(c)
        try:
            self.assertTrue(indicator.isHidden()); d=MobileTransferDialog(self.service); d.reject(); d.deleteLater()
            c.tick(); self.assertFalse(indicator.isHidden()); self.assertIn('15:00',indicator.text())
            self.now+=180; self.service.manager.connect(self.service.manager.session.token); c.tick()
            self.assertIn('Móvil conectado · 12:00',indicator.text())
            indicator.click(); self.assertTrue(indicator.isHidden()); self.assertIsNone(self.service.manager.session)
        finally: indicator.close(); indicator.deleteLater(); c.stop(); c.deleteLater(); self.app.processEvents()

    def test_automatic_second_batch_and_reentrant_tick(self):
        self.service.open(); m=self.service.manager; t=m.session.token; seen=[]
        def review(paths,partial):
            seen.append((paths,partial)); c.tick(); self.assertTrue(paths[0].exists())
            self.assertTrue(m.public_status(t)['processing'])
        c=DesktopSessionController(self.service,review); c.timer.stop()
        try:
            for i in range(2):
                b=m.begin(t,1,3); p=m.receive(t,b,f'{i}.txt',3,io.BytesIO(b'abc').read)
                c.tick(); self.assertEqual(len(seen),i); m.finish(t,b); c.tick(); self.app.processEvents(); c.tick()
                self.assertEqual(len(seen),i+1); self.assertFalse(p.exists()); m.authorize(t)
        finally: c.stop(); c.deleteLater(); self.app.processEvents()

    def test_disconnect_during_review_preserves_lease(self):
        self.service.open(); m=self.service.manager; t=m.session.token; seen=[]
        def review(paths,partial):
            i=SessionIndicator(c)
            try:
                i.click(); self.assertTrue(paths[0].exists()); self.assertTrue(i.isHidden()); seen.extend(paths)
            finally: i.close(); i.deleteLater()
        c=DesktopSessionController(self.service,review); c.timer.stop()
        try:
            b=m.begin(t,1,3); p=m.receive(t,b,'a.txt',3,io.BytesIO(b'abc').read); m.finish(t,b); c.tick(); self.app.processEvents()
            self.assertEqual(seen,[p]); self.assertFalse(p.exists()); self.assertEqual(m.public_status(t)['state'],'closed')
        finally: c.stop(); c.deleteLater(); self.app.processEvents()

    def test_controller_timer_updates_during_modal_review(self):
        self.service.open(); m=self.service.manager; t=m.session.token; seen=[]
        def review(paths,partial):
            d=QDialog(); i=SessionIndicator(c,d)
            self.now+=120
            def updated(st):
                if st['remaining']==780:
                    seen.append(i.text()); d.accept()
            c.changed.connect(updated)
            # Failsafe ensures failure never stalls the Windows runner.
            timeout=QTimer(d); timeout.setSingleShot(True); timeout.timeout.connect(d.reject); timeout.start(1500)
            try: d.exec()
            finally: c.changed.disconnect(updated); timeout.stop(); d.deleteLater()
        c=DesktopSessionController(self.service,review); c.timer.setInterval(20)
        try:
            b=m.begin(t,1,3); p=m.receive(t,b,'a.txt',3,io.BytesIO(b'abc').read); m.finish(t,b)
            c.tick(); self.app.processEvents()
            self.assertTrue(any('13:00' in text for text in seen)); self.assertFalse(p.exists())
        finally: c.stop(); c.deleteLater(); self.app.processEvents()

    def test_single_button_icon_focus_stable_size_and_keyboard(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton, QLabel
        from PySide6.QtTest import QTest
        self.service.open(); c=DesktopSessionController(self.service,lambda paths,partial:None); c.timer.stop()
        i=SessionIndicator(c)
        try:
            i.show(); self.app.processEvents()
            self.assertIsInstance(i,QPushButton)
            self.assertEqual(i.findChildren(QPushButton),[]); self.assertEqual(i.findChildren(QLabel),[])
            self.assertFalse(i.icon().isNull()); self.assertEqual(i.focusPolicy(),Qt.FocusPolicy.StrongFocus)
            size=i.size(); self.assertIn('Esperando conexión',i.text())
            self.service.manager.connect(self.service.manager.session.token); self.now+=845; c.tick()
            self.assertIn('Móvil conectado · 00:55',i.text()); self.assertIn('HEMOS DESCONECTADO',i.text()); self.assertEqual(i.size(),size)
            i.setFocus(); QTest.keyClick(i,Qt.Key.Key_Space); self.assertTrue(i.isHidden()); self.assertIsNone(self.service.manager.session)
        finally: i.close(); i.deleteLater(); c.stop(); c.deleteLater(); self.app.processEvents()

    def test_whole_button_surface_disconnects(self):
        from PySide6.QtCore import Qt, QPoint
        from PySide6.QtTest import QTest
        self.service.open(); c=DesktopSessionController(self.service,lambda paths,partial:None); c.timer.stop()
        i=SessionIndicator(c)
        try:
            i.show(); self.app.processEvents(); QTest.mouseClick(i,Qt.MouseButton.LeftButton,pos=QPoint(9,i.height()//2))
            self.assertTrue(i.isHidden()); self.assertIsNone(self.service.manager.session)
        finally: i.close(); i.deleteLater(); c.stop(); c.deleteLater(); self.app.processEvents()
