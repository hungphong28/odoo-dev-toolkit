import unittest,tempfile,os
from pathlib import Path
from test_project_execution_contract_v050 import ProjectExecutionContractTest as Fixture
from project_cli_v050 import lifecycle,historical
class Test(unittest.TestCase):
 def setUp(self):
    f=Fixture('test_deterministic_plan'); f.setUp(); self.addCleanup(f.doCleanups)
    p=f.plan(); self.args=(p,p['plan_sha256'],f.binding,f.binding_hash,f.args,f.criteria)
    t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.root=Path(t.name)
 def call(self,a,**kw): return lifecycle(self.root,a,self.args,**kw)
 def test_lifecycle(self):
    self.assertEqual(self.call('plan')['action'],'PLAN_READY'); self.assertEqual(self.call('status')['action'],'NOT_STARTED')
    self.call('approve',confirmation='APPROVE PROJECT FIXTURE'); r=self.call('run',response='fixture result'); self.assertFalse(r['provider_invoked']); self.assertEqual(self.call('resume')['action'],'REVIEW_REQUIRED')
    with self.assertRaises(ValueError): self.call('run',response='duplicate')
 def test_no_grant(self):
    self.call('plan')
    with self.assertRaises(FileNotFoundError): self.call('run',response='fixture')
 def test_wrong_approval(self):
    self.call('plan')
    with self.assertRaises(PermissionError): self.call('approve',confirmation='APPROVE PROJECT SYNTHETIC LIVE')
 def test_historical(self):
    old=os.environ.get('OLD'); rec=os.environ.get('REC')
    if not old or not rec:
        self.skipTest('Optional historical evidence not supplied')
    for root,provider,recovery in [(old,'codex',None),(old,'claude',rec),(rec,'antigravity',None)]:
        self.assertEqual(historical(root,provider,recovery)['action'],'CONTINUE_NEXT_GATE')
