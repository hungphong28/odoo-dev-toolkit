import unittest,tempfile,json,hashlib
from pathlib import Path
from native_runtime_reconcile_v050 import inspect
from native_controller_v050 import plan
from native_approval_v050 import fingerprint,ApprovalStore
from native_persistent_orchestrator_v050 import Orchestrator
class Test(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p=Path(t.name)
    self.j=Orchestrator(self.p/'j'); self.s=ApprovalStore(self.p/'s'); self.addCleanup(self.j.close); self.addCleanup(self.s.close)
    self.scope,_=plan('fixture','codex'); self.a=fingerprint(self.scope); self.job=self.p/('job-'+self.a); self.job.mkdir()
 def prepare(self,result='PASSED'):
    self.s.reserve(self.a,self.scope); self.s.start(self.a,self.scope)
    for n,v in [('record.json',{'provider':'codex','business_status':result}),('response.json',{'response':'fixture'}),('model-release.json',{'scope':self.scope,'approval':self.a})]: (self.job/n).write_text(json.dumps(v))
    raw=''.join(hashlib.sha256(x.read_bytes()).hexdigest()+'  '+x.name+'\n' for x in sorted(self.job.iterdir())).encode(); (self.job/'dispatch.sha256').write_bytes(raw); self.s.finish(self.a,hashlib.sha256(raw).hexdigest())
    with self.j.db: self.j.db.execute('insert into attempts values (?,?,?,?,?)',(self.a,'fixture','codex','FINISHED',result))
 def check(self): return inspect(self.j,self.s,'fixture',self.p)['action']
 def test_empty(self): self.assertEqual(self.check(),'NO_ATTEMPT')
 def test_pass(self): self.prepare(); self.assertEqual(self.check(),'CONTINUE_NEXT_GATE')
 def test_fail(self): self.prepare('FAILED'); self.assertEqual(self.check(),'DEBUG_CURRENT_TASK')
 def test_drift(self): self.prepare(); (self.job/'response.json').write_text('tampered'); self.assertEqual(self.check(),'STOP_EVIDENCE_DRIFT')
 def test_active(self):
    with self.j.db: self.j.db.execute('insert into attempts values (?,?,?,?,null)',(self.a,'fixture','codex','STARTED'))
    self.assertEqual(self.check(),'RECONCILE_SIDE_EFFECTS')
