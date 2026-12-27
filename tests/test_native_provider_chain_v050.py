import unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
from native_provider_chain_v050 import run_chain,PreflightUnavailable
from native_controller_v050 import plan
from native_approval_v050 import ApprovalStore,fingerprint
from native_authority_v050 import Authority
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
class Test(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p=Path(t.name)
    self.j=Orchestrator(self.p/'j'); self.a=Authority(self.p/'a'); self.s=ApprovalStore(self.p/'s'); self.l=ExecutionLedger(self.p/'l')
    for x in (self.j,self.a,self.s,self.l): self.addCleanup(x.close)
    with patch('native_authority_v050.os.getuid',return_value=0): self.g=[(p,self.a.issue(plan('fixture',p)[0],'APPROVE NATIVE MODEL')) for p in ('codex','claude')]
 def runit(self,fn): return run_chain(self.j,self.a,self.s,self.l,'fixture',self.g,self.p,fn)
 def unavailable(self,s,p,j,r):
    (j/'preflight-unavailable.json').write_text(json.dumps(dict(scope=fingerprint(s),cleanup_verified=True,model_released=False,reason='PROVIDER_UNAVAILABLE'))); raise PreflightUnavailable()
 def test_exhausted(self):
    self.assertEqual(self.runit(self.unavailable),'WAIT_PROVIDER_AVAILABLE'); self.assertEqual(len(self.j.status('fixture')),2)
 def test_unknown(self):
    def fn(*a): raise RuntimeError('quota')
    with self.assertRaises(RuntimeError): self.runit(fn)
    self.assertEqual(len(self.j.status('fixture')),1)
 def test_released(self):
    def fn(s,p,j,r): r(); self.unavailable(s,p,j,r)
    with self.assertRaises(RuntimeError): self.runit(fn)
    self.assertEqual(len(self.j.status('fixture')),1)
 def test_missing_proof(self):
    def fn(*a): raise PreflightUnavailable()
    with self.assertRaises(RuntimeError): self.runit(fn)
    self.assertEqual(len(self.j.status('fixture')),1)
 def test_replay(self):
    self.runit(self.unavailable)
    with self.assertRaises(RuntimeError): self.runit(self.unavailable)
