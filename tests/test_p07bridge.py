import unittest,tempfile,json,fcntl
from pathlib import Path
from unittest.mock import patch
from task_continuity import TaskStore,hash_value
from project_live_v050 import plan_for
from native_approval_v050 import fingerprint
from p07_native_reconcile_v050 import reconcile
class Test(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p=Path(t.name)
    self.scope,_=plan_for('codex'); self.h=fingerprint(self.scope)
    self.s=TaskStore(self.p/'task'); self.s.initialize('SYNTHETIC',self.scope['task'],hash_value('base'),self.h,'codex'); self.s.job_start(self.h,0)
    self.root=self.p/'native'; (self.root/'codex').mkdir(parents=True); self.path=self.root/'codex/scope.json'; self.path.write_text(json.dumps(self.scope)); self.path.chmod(0o600)
 def runcheck(self,rev=1): return reconcile(self.s,self.root,self.h,rev,self.p/'lock')
 def test_stale(self): self.assertEqual(self.runcheck(0)['action'],'STOP_STALE_REVISION')
 def test_active(self):
    with (self.p/'lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX); self.assertEqual(self.runcheck()['action'],'WAIT_ACTIVE_JOB')
 def test_drift(self):
    self.scope['prompt_sha256']='0'*64; self.path.write_text(json.dumps(self.scope)); self.assertEqual(self.runcheck()['action'],'STOP_SCOPE_DRIFT')
 def test_missing(self): self.assertEqual(self.runcheck()['action'],'RECONCILE_SIDE_EFFECTS')
 def test_verified_decision(self):
    with patch('p07_native_reconcile_v050.project_continuation',return_value=dict(action='CONTINUE_NEXT_GATE',execution_authorized=False,automatic_retry=False)) as m:
        self.assertEqual(self.runcheck()['action'],'CONTINUE_NEXT_GATE'); m.assert_called_once(); self.assertEqual(self.s.read()['revision'],1)
