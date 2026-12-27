import unittest
from unittest.mock import patch
import test_p07_lifecycle as fixture
import project_live_cli_v050 as c
from task_continuity import TaskStore
class Integrated(unittest.TestCase):
 def setUp(self):
    self.f=fixture.Lifecycle(); self.f.setUp(); self.addCleanup(self.f.doCleanups)
    self.addCleanup(patch.stopall); patch.object(c,'_native_lifecycle',side_effect=self.f.native).start()
    c.lifecycle(self.f.p,'plan','codex'); self.d=self.f.job/'continuity'
 def test_registry(self):
    self.assertTrue(c.verify(c.read(self.d/'memory.json')))
 def test_drift(self):
    (self.d/'initial-state.json').write_text('{}'); self.assertEqual(c.lifecycle(self.f.p,'resume','codex')['action'],'STOP_MEMORY_DRIFT')
 def test_active(self):
    c.put(self.f.job/'grant.json',{'scope_sha256':self.f.h})
    with self.assertRaises(RuntimeError): c.lifecycle(self.f.p,'run','codex')
    self.assertEqual(c.lifecycle(self.f.p,'resume','codex')['action'],'WAIT_ACTIVE_JOB')
    with patch.object(c,'process_status',return_value='UNKNOWN'):
        self.assertEqual(c.lifecycle(self.f.p,'resume','codex')['action'],'RECONCILE_SIDE_EFFECTS')
