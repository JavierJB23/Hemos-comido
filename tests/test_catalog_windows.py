"""The catalog is byte-authenticated after canonicalizing only CRLF."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from app import culinary
from app.resources import resource_path
import test_block10 as integration
from test_shopping import ing


class CatalogWindowsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'catalog.json'
        self.original = resource_path('assets/culinary_catalog.json').read_bytes().replace(b'\r\n', b'\n')
        self.crlf = self.original.replace(b'\n', b'\r\n')
        self.addCleanup(self.clear_cache)

    @staticmethod
    def clear_cache():
        culinary.identity.cache_clear()
        culinary.catalog.cache_clear()

    def load(self, data):
        self.clear_cache()
        self.path.write_bytes(data)
        with patch.object(culinary, 'resource_path', return_value=self.path):
            return culinary.catalog()

    def test_original_lf(self):
        self.assertEqual(hashlib.sha256(self.original).hexdigest(), culinary.CATALOG_SHA256)
        records, index = self.load(self.original)
        self.assertEqual(len(records), 655)
        self.assertEqual(set(index.values()), set(records))

    def test_crlf_identical_records_and_factors(self):
        self.assertNotEqual(hashlib.sha256(self.crlf).hexdigest(), culinary.CATALOG_SHA256)
        first = self.load(self.original)
        second = self.load(self.crlf)
        self.assertIsNot(first[0], second[0])
        self.assertEqual(first, second)

    def test_crlf_conversion_and_aggregation_deterministic(self):
        def calculate(data):
            self.load(data)
            with patch.object(culinary, 'resource_path', return_value=self.path):
                return integration.requirements(
                    ing(1, 'Pollo', 200, 'g'), ing(1, 'Pollo', 2, 'filetes'),
                    ing(1, 'Carne picada pollo', 250, 'g'),
                    ing(1, 'Carne picada de pollo', 500, 'g'),
                    ing(1, 'Salsa de soja', 2, 'cdas'), ing(1, 'Salsa soja', 20, 'ml'))
        a, b, c = calculate(self.original), calculate(self.crlf), calculate(self.crlf)
        self.assertEqual(a, b)
        self.assertEqual(b, c)
        self.assertEqual({r.display_name: str(r.required_quantity) for r in b},
                         {'Pollo': '460', 'Carne picada de pollo': '750', 'Salsa de soja': '50'})

    def test_modified_factor_and_density_rejected(self):
        for field in ('factors', 'density'):
            with self.subTest(field=field):
                obj = json.loads(self.original)
                record = next(r for r in obj['ingredients'] if r.get(field))
                entry = next(iter(record[field].values())) if field == 'factors' else record[field]
                entry['factor'] = '0.12345'
                # Preserve the original serialization style to isolate the actual data edit.
                modified = (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
                self.assertNotEqual(json.loads(modified), json.loads(self.original))
                for data in (modified, modified.replace(b'\n', b'\r\n')):
                    with self.assertRaisesRegex(ValueError, 'no corresponde'):
                        self.load(data)

    def test_corruption_rejected(self):
        for data in (self.original[:-20], self.crlf + b'x', self.original.replace(b'\n', b'\r')):
            with self.assertRaisesRegex(ValueError, 'no corresponde'):
                self.load(data)

    def test_incompatible_version_rejected_even_with_matching_digest(self):
        obj = json.loads(self.original)
        obj['version'] += 1
        data = json.dumps(obj).encode('utf-8')
        with self.assertRaisesRegex(ValueError, 'no corresponde'):
            self.load(data)
        # Only in the isolated test, bypass the hash gate to exercise the separate version check.
        with patch.object(culinary, 'CATALOG_SHA256', hashlib.sha256(data).hexdigest()):
            with self.assertRaisesRegex(ValueError, 'Catálogo incompatible'):
                self.load(data)
