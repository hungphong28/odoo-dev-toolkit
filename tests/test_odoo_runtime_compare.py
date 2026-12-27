import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
from odoo_runtime_compare import compare

class RuntimeCompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'odoo').mkdir()
        (self.root / 'odoo/release.py').write_text('version_info = (19, 0, 0)\n')
    def test_match_not_verified(self):
        result = compare(self.root, 'Odoo Server 19.0-20261224')
        self.assertEqual(result['comparison'], 'MATCH_UNVERIFIED')
        self.assertFalse(result['runtime_verified'])
    def test_mismatch(self):
        self.assertEqual(compare(self.root, '18.0')['comparison'], 'MISMATCH')
    def test_invalid(self):
        for value in ('19.0\n18.0', 'unknown', None):
            with self.assertRaises(ValueError):
                compare(self.root, value)

if __name__ == '__main__':
    unittest.main()
