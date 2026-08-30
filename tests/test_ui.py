from __future__ import annotations

import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path

# Permite construir widgets en CI sin una pantalla física.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from app.import_service import ImportService
from app.repository import RecipeRepository
from app.ui import MainWindow


def silent_logger():
    logger = logging.getLogger("test_hemos_ui")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.DEBUG)
    return logger


class Block01UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["hemos-comido-ui-test"])

    def test_main_window_can_be_constructed(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "hemos.sqlite3"
            logger = silent_logger()
            repo = RecipeRepository(db, logger)
            service = ImportService(repo, logger)
            window = MainWindow(repo, service, logger)
            try:
                self.assertEqual(window.tables.__len__(), 2)
                self.assertEqual(window.windowTitle(), "Hemos Comido — v0.1 BLOCK 01 FIX01")
            finally:
                window.close()
                window.deleteLater()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)
