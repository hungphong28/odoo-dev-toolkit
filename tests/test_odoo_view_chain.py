import tempfile
import unittest
from pathlib import Path
from source_graph import refresh
from odoo_view_chain import trace_chain

class ChainTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)/'source'; root.mkdir(); self.db=root.parent/'index.sqlite'
        addon=root/'a'; addon.mkdir(); (addon/'__manifest__.py').write_text(repr({'name':'a','depends':[]}))
        (addon/'views.xml').write_text('<odoo>'+''.join('<record id="'+n+'" model="ir.ui.view">'+('<field name="inherit_id" ref="'+p+'"/>' if p else '')+'</record>' for n,p in [('root',''),('child','root'),('grand','child'),('x','y'),('y','x')])+'</odoo>')
        refresh(root,self.db)
    def test_transitive(self):
        r=trace_chain(self.db,'a.root'); self.assertEqual(r['edges'],[('a.child','a.grand'),('a.root','a.child')]); self.assertFalse(r['cycle_detected']); self.assertFalse(r['runtime_verified'])
    def test_cycle(self):
        self.assertTrue(trace_chain(self.db,'a.x')['cycle_detected'])
    def test_limit(self):
        self.assertTrue(trace_chain(self.db,'a.root',1)['truncated'])
    def test_unknown(self):
        self.assertEqual(trace_chain(self.db,'a.missing')['status'],'UNCERTAIN')
    def test_invalid_limit(self):
        with self.assertRaises(ValueError): trace_chain(self.db,'a.root',0)
