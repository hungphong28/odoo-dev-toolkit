import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from native_continuity_controller_v050 import continuation,plan,execute
from native_authority_v050 import Authority
from native_approval_v050 import ApprovalStore
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
class Test(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p=Path(t.name)
    for n,c in [('a',Authority),('s',ApprovalStore),('j',Orchestrator),('l',ExecutionLedger)]:
        x=c(self.p/n); setattr(self,n,x); self.addCleanup(x.close)
    self.scope,self.prompt=plan('fixture','codex'); self.job=self.p/'job'; self.job.mkdir()
 def grant(self):
    with patch('native_authority_v050.os.getuid',return_value=0): return self.a.issue(self.scope,'APPROVE NATIVE MODEL')
 def runit(self,answer):
    def transport(release):
        release(); return dict(provider='codex',session_id='fixture',execution_id='fixture',execution_kind='SIMULATED'),answer
    return execute(self.j,self.a,self.s,self.l,self.scope,self.prompt,self.grant(),self.job,transport)
 def decision(self): return continuation(self.j,self.s,'fixture','codex','CONFIRMED_QUOTA',{},checkpoint_verified=True)['action']
 def test_success(self):
    self.assertEqual(self.runit('MAX_DISPATCH_OK 21'),'PASSED'); self.assertEqual(self.decision(),'CONTINUE_NEXT_GATE'); self.assertTrue((self.job/'dispatch.sha256').is_file()); self.assertEqual(self.l.db.execute('select count(*) from executions').fetchone()[0],1)
 def test_business(self):
    self.assertEqual(self.runit('wrong'),'FAILED'); self.assertEqual(self.decision(),'DEBUG_CURRENT_TASK')
 def test_uncertain(self):
    def transport(release): release(); raise RuntimeError('lost')
    with self.assertRaises(RuntimeError): execute(self.j,self.a,self.s,self.l,self.scope,self.prompt,self.grant(),self.job,transport)
    self.assertEqual(self.decision(),'RECONCILE_SIDE_EFFECTS')
 def test_router(self):
    states={'claude':dict(authenticated=True,live_verified=True,execution_authorized=True,scope_compatible=True,available=True,billing_mode='SUBSCRIPTION')}
    r=continuation(self.j,self.s,'fixture','codex','CONFIRMED_QUOTA',states,checkpoint_verified=True); self.assertEqual(r['action'],'FAILOVER_PROVIDER'); self.assertFalse(r['execution_authorized'])
