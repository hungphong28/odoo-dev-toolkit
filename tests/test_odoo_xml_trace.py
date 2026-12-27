import tempfile
import unittest
from pathlib import Path
from source_graph import refresh
from odoo_xml_trace import trace_xml

class XMLTraceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)/'source'; root.mkdir(); self.db=root.parent/'index.sqlite'
        for name, xml in [('a','<record id="form" model="ir.ui.view"/> <record id="local" model="ir.ui.view"><field name="inherit_id" ref="form"/></record>'),('b','<record id="form" model="ir.ui.view"/><record id="child" model="ir.ui.view"><field name="inherit_id" ref="a.form"/></record>')]:
            addon=root/name; addon.mkdir(); (addon/'__manifest__.py').write_text(repr({'name':name,'depends':[]})); (addon/'views.xml').write_text('<odoo>'+xml+'</odoo>')
        refresh(root,self.db)
    def test_exact(self):
        r=trace_xml(self.db,'a.form'); self.assertEqual(r['status'],'FOUND_STATIC'); self.assertEqual({x['addon'] for x in r['definitions']},{'a'}); self.assertFalse(r['runtime_verified'])
    def test_inheritance(self):
        self.assertEqual({x['name'] for x in trace_xml(self.db,'a.form')['direct_inheriting_views']},{'a.local','b.child'})
    def test_unknown(self):
        self.assertEqual(trace_xml(self.db,'a.missing')['status'],'UNCERTAIN')
    def test_invalid(self):
        with self.assertRaises(ValueError): trace_xml(self.db,'form')
