import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from project_live_cli_v050 import lifecycle,CONFIRM
class Test(unittest.TestCase):
 def setUp(self):
    t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.p=Path(t.name)
 def call(self,action,confirmation=None): return lifecycle(self.p,action,'codex',confirmation)
 def test_plan_status(self):
    self.assertEqual(self.call('plan')['action'],'PLAN_READY'); self.assertEqual(self.call('status')['action'],'WAIT_APPROVAL')
 def test_no_grant(self):
    self.call('plan')
    with patch('project_live_cli_v050.runner.execute') as invoke:
        with self.assertRaises(FileNotFoundError): self.call('run')
        invoke.assert_not_called()
 def test_wrong_approval(self):
    self.call('plan')
    with self.assertRaises(PermissionError): self.call('approve','wrong')
 def test_approval_and_replay(self):
    self.call('plan'); self.call('approve',CONFIRM)
    self.assertEqual(self.call('resume')['action'],'WAIT_RUN')
    with self.assertRaises(ValueError): self.call('approve',CONFIRM)
    (self.p/'codex/workspace').mkdir()
    with self.assertRaises(ValueError): self.call('run')
    self.assertEqual(self.call('resume')['action'],'RECONCILE_SIDE_EFFECTS')
