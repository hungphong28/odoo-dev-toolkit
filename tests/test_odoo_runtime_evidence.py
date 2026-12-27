import tempfile
import unittest
from pathlib import Path
from odoo_runtime_evidence import inspect_release, plan_from_source

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root/'odoo').mkdir(); self.path=self.root/'odoo/release.py'
    def test_source(self):
        self.path.write_text("version_info = (19, 0, 0, 'final', 0)\nraise RuntimeError('never execute')")
        result=plan_from_source(self.root,['model'],'high','L')
        self.assertEqual(result['runtime_version'],'19.0'); self.assertTrue(result['source_version_verified']); self.assertFalse(result['version_verified'])
    def test_dynamic(self):
        self.path.write_text('version_info = (major, 0)')
        with self.assertRaises(ValueError): inspect_release(self.root)
    def test_duplicate(self):
        self.path.write_text('version_info = (19,0)\nversion_info = (18,0)')
        with self.assertRaises(ValueError): inspect_release(self.root)
    def test_symlink(self):
        other=self.root/'other'; other.write_text('version_info=(19,0)'); self.path.symlink_to(other)
        with self.assertRaises(ValueError): inspect_release(self.root)
