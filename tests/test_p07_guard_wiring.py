import unittest
from unittest.mock import patch
import test_p07_integrated as fixture
import project_live_cli_v050 as c
class GuardIntegration(unittest.TestCase):
 def test_active_container_blocks_resume_and_status(self):
    f=fixture.Integrated(); f.setUp(); self.addCleanup(f.doCleanups)
    c.put(f.f.job/'grant.json',{'scope_sha256':f.f.h})
    with self.assertRaises(RuntimeError): c.lifecycle(f.f.p,'run','codex')
    with patch('p07_container_guard.observe',return_value='ACTIVE'), patch.object(c,'recover') as recovery:
        for action in ('status','resume'):
            self.assertEqual(c.lifecycle(f.f.p,action,'codex')['action'],'WAIT_ACTIVE_JOB')
        recovery.assert_not_called()
