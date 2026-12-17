import importlib.machinery, importlib.util
from pathlib import Path
import unittest
path=Path(__file__).resolve().parents[1]/'bin/max-browser-qa'
loader=importlib.machinery.SourceFileLoader('browser_cli',str(path));spec=importlib.util.spec_from_loader(loader.name,loader);mod=importlib.util.module_from_spec(spec);loader.exec_module(mod)
class Config(unittest.TestCase):
    def setUp(self): self.cfg=dict(environment='dev',url='https://dev.example.invalid',database='demo_dev',odoo_version=19)
    def test_valid(self): self.assertEqual(mod.parse_config(self.cfg),self.cfg)
    def test_rejections(self):
        for patch in [dict(environment='prod'),dict(url='http://dev.example.invalid'),dict(url='https://user:pass@dev.example.invalid'),dict(url='https://dev.example.invalid/path'),dict(database=''),dict(odoo_version=17),dict(odoo_version='19'),dict(password='oops'),dict(checks=[dict(path='//other',selector='a')]),dict(checks=[dict(path='/web/../other',selector='a')]),dict(checks=[dict(selector='a',script='no')])]:
            with self.subTest(patch=patch),self.assertRaises(mod.Blocked): mod.parse_config(dict(self.cfg,**patch))
    def test_reviewed_rpc_config(self):
        commit='a'*40;methods=[dict(model='custom.demo',method='get_status')]
        cfg=mod.parse_config(dict(self.cfg,read_rpc=dict(source_commit=commit,methods=methods)))
        self.assertEqual(mod.verify_read_rpc(cfg,commit),methods)
        with self.assertRaises(mod.Blocked): mod.verify_read_rpc(cfg,'b'*40)
        self.assertEqual(mod.verify_read_rpc(self.cfg,commit),[])
        for invalid in [dict(source_commit='main',methods=methods),dict(source_commit=commit,methods=[dict(model='*',method='get_status')]),dict(source_commit=commit,methods=[dict(model='custom.demo',method='write')]),dict(source_commit=commit,methods=[dict(model='custom.demo',method='get_*')]),dict(source_commit=commit,methods=methods*2),dict(source_commit=commit,methods=[dict(model='custom.demo',method='get_status',args=[])])]:
            with self.subTest(invalid=invalid),self.assertRaises(mod.Blocked):mod.parse_config(dict(self.cfg,read_rpc=invalid))
    def test_read_only_check(self): mod.parse_config(dict(self.cfg,checks=[dict(path='/odoo/action-12',selector='.o_list_view',text='Demo')]))
if __name__=='__main__': unittest.main()
