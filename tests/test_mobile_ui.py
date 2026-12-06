import io
import os
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
from app.import_review_ui import SourceChoiceDialog
from app.mobile_transfer import MobileTransferService
from app.mobile_transfer_ui import MobileTransferDialog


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
        try:
            m=self.service.manager; t=m.session.token; body=b'Patata: 100 g'
            b=m.begin(t,1,len(body)); p=m.receive(t,b,'receta.txt',len(body),io.BytesIO(body).read)
            d.refresh(); self.assertFalse(d.review_button.isEnabled()); m.finish(t,b); d.refresh()
            self.assertTrue(d.review_button.isEnabled()); d.reject(); self.assertTrue(p.exists())
        finally: d.deleteLater(); self.app.processEvents()
        d=MobileTransferDialog(self.service)
        try:
            d.review_button.click(); self.assertEqual(d.paths,(p,)); self.assertEqual(d.result(),QDialog.DialogCode.Accepted)
            self.service.manager.release(); self.assertFalse(p.exists())
        finally: d.deleteLater(); self.app.processEvents()
    def test_end_session_confirmation_invalidates_only_when_confirmed(self):
        d=MobileTransferDialog(self.service)
        try:
            token=self.service.manager.session.token
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No): d.end_session()
            self.service.manager.authorize(token)
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes): d.end_session()
            self.assertIsNone(self.service.manager.session)
        finally: d.reject(); d.deleteLater(); self.app.processEvents()
