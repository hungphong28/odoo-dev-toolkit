import unittest
from unittest.mock import patch
from test_p07bridge import Test as Fixture
from p07_recovery_v050 import recover
class Recovery(unittest.TestCase):
 def setUp(self):
    self.f=Fixture(); self.f.setUp(); self.addCleanup(self.f.doCleanups)
    self.receipt=self.f.p/'receipt.json'
 def runcheck(self,rev=1):
    f=self.f; return recover(f.s,f.root,f.h,rev,self.receipt,f.p/'lock')
 def test_missing(self): self.assertEqual(self.runcheck()['action'],'RECONCILE_SIDE_EFFECTS')
 def test_stale(self): self.assertEqual(self.runcheck(0)['action'],'STOP_STALE_REVISION')
 def test_success_and_replay(self):
    for n in ('model-release.json','project-result.json','record.json','response.json'):
        p=self.f.path.parent/n; p.write_text('{}'); p.chmod(0o600)
    with patch('p07_recovery_v050.project_continuation',return_value=dict(action='CONTINUE_NEXT_GATE',execution_authorized=False,automatic_retry=False)):
        self.assertEqual(self.runcheck()['action'],'REVIEW_NEXT_GATE')
        self.assertEqual(self.runcheck(2)['action'],'STOP_JOB_NOT_STARTED')
        self.assertEqual(self.f.s.read()['revision'],2)
