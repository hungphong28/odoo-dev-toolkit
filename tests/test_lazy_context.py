import tempfile
import unittest
from pathlib import Path
from source_graph import refresh, relations, context
from skill_router import read_selected

class LazyContextTest(unittest.TestCase):
    def test_static_candidates(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); root=p/'source'; a=root/'addon';a.mkdir(parents=True)
            (a/'__manifest__.py').write_text("{'name':'demo','depends':[]}")
            (a/'a.py').write_text("from odoo import models\nclass A:\n    def run(self):\n        self.compute()\n")
            db=p/'graph.sqlite'
            refresh(root,db)
            rows=relations(db,'compute')['records']
            self.assertEqual(rows[0]['caller'],'A.run')
            self.assertEqual(rows[0]['name'],'self.compute')
            self.assertEqual(context(db,'self.compute')['records'],[])
            self.assertTrue(relations(db,'odoo.models')['records'])
            self.assertEqual(refresh(root,db)['changed'],0)
    def test_selected_only(self):
        r=read_selected(['odoo'],'low','max-odoo-source')
        self.assertFalse(r['execution_authorized'])
        self.assertIn('content',r)
        with self.assertRaises(ValueError): read_selected([],'low','max-odoo-source')
