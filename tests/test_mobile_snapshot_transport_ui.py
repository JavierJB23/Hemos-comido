"""Actual Qt optical UI and demo mode; no dependency on another PC."""
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from app.mobile_snapshot import parse_snapshot
from app.mobile_snapshot_ui import SnapshotDialog

class MobileTransportUiTests(unittest.TestCase):
    def test_optical_buttons_and_close(self):
        app=QApplication.instance() or QApplication([])
        p=parse_snapshot((Path(__file__).resolve().parents[1]/'TEST_DATA/block11/weekly.hcdata.json').read_bytes())
        d=SnapshotDialog(p,demo=True);d.show();app.processEvents()
        try:
            self.assertIn('SEMANAL',d.info.text());self.assertIn('16/12/2026',d.info.text());self.assertNotIn('bytes',d.info.text())
            QTest.mouseClick(d.data_button,Qt.MouseButton.LeftButton);self.assertGreater(len(d.frames),1);self.assertTrue(d.frames[0].startswith('HCD1:d:'));self.assertFalse(d.qr.pixmap().isNull())
            QTest.mouseClick(d.pause,Qt.MouseButton.LeftButton);self.assertFalse(d.optical_timer.isActive());self.assertEqual(d.pause.text(),'REANUDAR');d.advance();self.assertEqual(d.index,1)
            QTest.mouseClick(d.restart,Qt.MouseButton.LeftButton);self.assertEqual(d.index,0);QTest.mouseClick(d.pause,Qt.MouseButton.LeftButton);self.assertTrue(d.optical_timer.isActive())
        finally:d.reject();app.processEvents()
        self.assertFalse(d.optical_timer.isActive());self.assertFalse(d.timer.isActive());self.assertFalse(d.frames)
