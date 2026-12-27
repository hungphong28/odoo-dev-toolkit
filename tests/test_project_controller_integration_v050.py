import os, unittest,json
from pathlib import Path
from native_continuity_controller_v050 import project_continuation as decide
class Test(unittest.TestCase):
 def setUp(self):
    self.old=Path(os.environ['OLD']); self.rec=Path(os.environ['REC'])
    self.scope=json.loads((self.old/'claude/scope.json').read_text())
 def check(self,action,**kw):
    d=decide(self.old,self.scope,**kw); self.assertEqual(d['action'],action); self.assertFalse(d['execution_authorized']); self.assertFalse(d['automatic_retry'])
 def test_expired(self): self.check('WAIT_AUTHENTICATION')
 def test_login(self): self.check('WAIT_RETRY_APPROVAL',authentication_verified=True)
 def test_approval(self): self.check('RECONCILE_AND_PREPARE_NEW_GRANT',authentication_verified=True,retry_approved=True)
 def test_recovered(self): self.check('CONTINUE_NEXT_GATE',recovery=self.rec)
 def test_active(self): self.check('WAIT_ACTIVE_JOB',active_job=True,recovery=self.rec)
 def test_missing(self): self.check('RECONCILE_SIDE_EFFECTS',recovery=self.rec/'missing')
 def test_drift(self):
    self.scope['prompt_sha256']='0'*64; self.check('RECONCILE_SIDE_EFFECTS')
 def test_codex(self):
    self.scope=json.loads((self.old/'codex/scope.json').read_text()); self.check('CONTINUE_NEXT_GATE')
 def test_antigravity(self):
    s=json.loads((self.rec/'antigravity/scope.json').read_text()); self.assertEqual(decide(self.rec,s)['action'],'CONTINUE_NEXT_GATE')
