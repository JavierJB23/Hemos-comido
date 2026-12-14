"""New normal dialog only: one static QR, no partial QR, diagnostic isolated."""
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from app.mobile_snapshot import parse_snapshot
from app.mobile_compact_ui import CompactSnapshotDialog
from app.mobile_compact import decode
from app.shopping_qr import SingleQRCapacityError

class CompactUiTests(unittest.TestCase):
    def test_static_normal_dialog_and_isolated_probe(self):
        app=QApplication.instance() or QApplication([]);p=parse_snapshot((Path(__file__).resolve().parents[1]/'TEST_DATA/block11/weekly.hcdata.json').read_bytes());d=CompactSnapshotDialog(p);d.show();app.processEvents()
        try:
            self.assertTrue(d.code.startswith('HCM1:'));self.assertFalse(d.qr.pixmap().isNull());self.assertFalse(d.options.isVisible());self.assertFalse(d.timer.isActive());self.assertFalse(decode(d.code)['demo']);original=d.code;app.processEvents();self.assertEqual(d.code,original)
            d.options_button.click();d.sample.click();self.assertTrue(decode(d.code)['demo']);d.sample.click();self.assertEqual(d.code,original)
            with patch('app.mobile_compact_ui.encode',side_effect=SingleQRCapacityError('No cabe')):d.show_code();self.assertIsNone(d.code);self.assertTrue(d.qr.pixmap().isNull());self.assertIn('No cabe',d.status.text())
        finally:d.reject();app.processEvents()
        self.assertFalse(d.timer.isActive())
