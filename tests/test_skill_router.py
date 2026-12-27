import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from skill_router import select
class SkillRouterTests(unittest.TestCase):
    def test_odoo(self):
        r=select(['odoo','model'],'low'); self.assertIn('max-odoo-source',r['skills']); self.assertIn('max-orm-model-design',r['skills']); self.assertFalse(r['execution_authorized'])
    def test_high_risk(self):
        self.assertIn('max-security-approval',select([], 'high')['skills'])
    def test_invalid_risk(self):
        with self.assertRaises(ValueError): select([], 'unknown')
    def test_invalid_tags(self):
        with self.assertRaises(ValueError): select('odoo','low')
    def test_normalization(self):
        self.assertEqual(select([' OWL '],'low'),select(['owl'],'low'))
if __name__=='__main__': unittest.main()
