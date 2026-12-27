import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import project_live_cli_v050 as c
from task_continuity import TaskStore
class Lifecycle(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p=Path(self.tmp.name)
    self.scope,_=c.plan_for('codex'); self.h=c.fingerprint(self.scope)
    self.job=self.p/'codex'
 def native(self,root,action,provider,confirmation=None):
    if action=='plan': self.job.mkdir(mode=0o700); c.put(self.job/'scope.json',self.scope)
    if action=='run': raise RuntimeError('interrupted')
    return {'action':action}
 def test_interruption(self):
    with patch.object(c,'_native_lifecycle',side_effect=self.native):
        c.lifecycle(self.p,'plan','codex'); c.put(self.job/'grant.json',{'scope_sha256':self.h})
        with self.assertRaises(RuntimeError): c.lifecycle(self.p,'run','codex')
        self.assertEqual(TaskStore(self.job/'continuity').read()['jobs'][self.h]['state'],'STARTED')
        self.assertEqual(c.lifecycle(self.p,'status','codex')['action'],'RECONCILIATION_REQUIRED')
        with self.assertRaises(ValueError): c.lifecycle(self.p,'run','codex')
        self.assertEqual(c.lifecycle(self.p,'resume','codex')['action'],'WAIT_ACTIVE_JOB')
 def test_legacy_block(self):
    with self.assertRaises(ValueError): c.lifecycle(self.p,'run','codex')
 def test_plan(self):
    with patch.object(c,'_native_lifecycle',side_effect=self.native): c.lifecycle(self.p,'plan','codex')
    self.assertEqual(TaskStore(self.job/'continuity').read()['scope'],self.h)
