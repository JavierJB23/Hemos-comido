"""Non-Qt checks of test module discovery safety."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.run_tests import duplicate_test_modules


class PreviewPreflightTests(unittest.TestCase):
    def test_duplicate_modules_detected_without_deleting_files(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'tests').mkdir()
            expected=root/'tests/test_block10_fix02_ui.py';expected.write_text('# test')
            self.assertEqual(duplicate_test_modules(root),{})
            duplicate=root/'test_block10_fix02_ui.py';duplicate.write_text('# duplicate')
            self.assertEqual(set(duplicate_test_modules(root)['test_block10_fix02_ui']),{expected,duplicate})
            self.assertTrue(expected.exists());self.assertTrue(duplicate.exists())
            duplicate.unlink();self.assertEqual(duplicate_test_modules(root),{})
