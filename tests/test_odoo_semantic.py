import tempfile
import unittest
from pathlib import Path
from source_graph import refresh
from odoo_semantic import trace

class SemanticTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)/'source'; root.mkdir(); self.db=root.parent/'index.sqlite'
        for name,model,decl in [('a','sale.order','_name'),('b','sale.order','_inherit'),('c','stock.picking','_name')]:
            addon=root/name; addon.mkdir(); (addon/'__manifest__.py').write_text(repr({'name':name,'depends':[]}))
            (addon/'models.py').write_text(f'class Demo:\n    {decl} = {model!r}\n    note = fields.Char()\n')
        refresh(root,self.db)
    def test_exact_field(self):
        result=trace(self.db,'sale.order','note'); self.assertEqual(result['status'],'FOUND_STATIC'); self.assertEqual({r['addon'] for r in result['records']},{'a','b'}); self.assertFalse(result['runtime_verified'])
    def test_missing(self):
        self.assertEqual(trace(self.db,'sale.order','missing')['status'],'UNCERTAIN')
    def test_model(self):
        self.assertEqual(trace(self.db,'sale.order')['status'],'FOUND_STATIC')
    def test_invalid(self):
        with self.assertRaises(ValueError): trace(self.db,'')
