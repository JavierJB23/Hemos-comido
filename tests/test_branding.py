from __future__ import annotations

import logging
import os
import struct
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication

from app.branding import (
    APP_FONT_LICENSE,
    APP_FONT_TTF,
    APP_ICON_ICO,
    APP_ICON_PNG,
    APP_FONT_NAME_HINT,
    application_icon,
    load_application_font,
)
from app.resources import resource_path


def silent_logger():
    logger = logging.getLogger("test_hemos_branding_fix02")
    logger.handlers.clear()
    logger.addHandler(logging.NullHandler())
    logger.setLevel(logging.DEBUG)
    return logger


class Fix02BrandingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["hemos-comido-branding-test"])

    def test_a_icon_resources_exist_and_qicon_is_valid(self):
        self.assertTrue(resource_path(APP_ICON_PNG).is_file())
        self.assertTrue(resource_path(APP_ICON_ICO).is_file())
        self.assertFalse(application_icon().isNull())

    def test_b_windows_ico_is_real_multiresolution(self):
        data = resource_path(APP_ICON_ICO).read_bytes()
        self.assertGreater(len(data), 1000)
        reserved, icon_type, count = struct.unpack_from("<HHH", data, 0)
        self.assertEqual(reserved, 0)
        self.assertEqual(icon_type, 1)
        self.assertGreaterEqual(count, 7)
        entries = []
        for index in range(count):
            width, height = struct.unpack_from("<BB", data, 6 + index * 16)
            entries.append((256 if width == 0 else width, 256 if height == 0 else height))
        for size in (16, 24, 32, 48, 64, 128, 256):
            self.assertIn((size, size), entries)

    def test_c_nunito_sans_resource_loads_from_application_resources(self):
        font_path = resource_path(APP_FONT_TTF)
        self.assertTrue(font_path.is_file(), f"Falta recurso tipográfico: {font_path}")
        family = load_application_font(self.app, silent_logger())
        self.assertIn("Nunito", family)
        self.assertTrue(self.app.font().family())

    def test_d_font_loading_has_safe_fallback(self):
        before = self.app.font().family()
        family = load_application_font(
            self.app,
            silent_logger(),
            "assets/fonts/__font_that_does_not_exist__.ttf",
        )
        self.assertEqual(family, self.app.font().family())
        self.assertTrue(family or before)

    def test_e_font_license_is_packaged_in_project(self):
        license_path = resource_path(APP_FONT_LICENSE)
        self.assertTrue(license_path.is_file())
        text = license_path.read_text(encoding="utf-8")
        self.assertIn("SIL OPEN FONT LICENSE Version 1.1", text)
        self.assertIn("Nunito Sans Project Authors", text)
        self.assertEqual(APP_FONT_NAME_HINT, "Nunito Sans")


if __name__ == "__main__":
    unittest.main(verbosity=2)
