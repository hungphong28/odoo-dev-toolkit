import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from native_controller_v050 import execute,plan
from native_authority_v050 import Authority
from native_persistent_orchestrator_v050 import Orchestrator
class Test(unittest.TestCase):
 def setUp(self):
    self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.p=Path(self.t.name); self.a=Authority(self.p/'a'); self.addCleanup(self.a.close); self.j=Orchestrator(self.p/'j'); self.addCleanup(self.j.close); self.s,self.prompt=plan('fixture','codex')
 def grant(self):
    with patch('native_authority_v050.os.getuid',return_value=0): return self.a.issue(self.s,'APPROVE NATIVE MODEL')
 def runit(self,key): return execute(self.j,self.a,None,None,self.s,self.prompt,key,self.p,None)
 def test_denied(self):
    with self.assertRaises(PermissionError): self.runit('bad')
    self.assertEqual(self.j.status('fixture'),[])
 def test_success(self):
    with patch('native_controller_v050.dispatcher.dispatch',return_value='PASSED') as d: self.assertEqual(self.runit(self.grant()),'PASSED'); d.assert_called_once()
    self.assertEqual(self.j.status('fixture')[0]['state'],'FINISHED')
 def test_uncertain(self):
    with patch('native_controller_v050.dispatcher.dispatch',side_effect=RuntimeError('lost')):
        with self.assertRaises(RuntimeError): self.runit(self.grant())
    self.assertEqual(self.j.status('fixture')[0]['state'],'STARTED')
    with patch('native_controller_v050.dispatcher.dispatch') as d:
        with self.assertRaises(RuntimeError): self.runit(self.grant())
        d.assert_not_called()
 def test_failed(self):
    with patch('native_controller_v050.dispatcher.dispatch',return_value='FAILED'): self.assertEqual(self.runit(self.grant()),'FAILED')
    self.assertEqual(self.j.status('fixture')[0]['result'],'FAILED')
 def test_scope(self):
    k=self.grant(); self.s,self.prompt=plan('fixture','claude')
    with self.assertRaises(PermissionError): self.runit(k)
