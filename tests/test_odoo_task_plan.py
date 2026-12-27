import unittest
from odoo_task_plan import plan
class PlanTests(unittest.TestCase):
    def test_plan(self):
        p=plan(['model'],'high','19.0-20261224','XL'); self.assertEqual(len(p['gates']),9); self.assertIn('max-security-approval',p['skills']); self.assertIn('max-odoo-source',p['skills']); self.assertFalse(p['execution_authorized']); self.assertFalse(p['version_verified'])
    def test_version(self):
        with self.assertRaises(ValueError): plan([], 'low','latest','S')
    def test_size(self):
        with self.assertRaises(ValueError): plan([], 'low','19.0','XXL')
