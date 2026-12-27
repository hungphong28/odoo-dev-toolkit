import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import agent_readiness as r

class ReadinessTests(unittest.TestCase):
    def test_blocked_skips_probe(self):
        with patch.object(r,'inspect',return_value={'request_sha256':'x','host_blockers':['ROOT_RUNTIME']}), patch.object(r,'probe') as probe:
            result=r.assess({}); probe.assert_not_called(); self.assertEqual(result['status'],'BLOCKED')
    def test_probe_failure(self):
        with patch.object(r,'inspect',return_value={'request_sha256':'x','host_blockers':[]}), patch.object(r,'probe',return_value={'status':'BLOCKED','reason':'PROBE_FAILED'}):
            self.assertEqual(r.assess({})['blockers'],['PROBE_FAILED'])
    def test_pass_never_authorizes(self):
        with patch.object(r,'inspect',return_value={'request_sha256':'x','host_blockers':[]}), patch.object(r,'probe',return_value={'status':'PROBE_PASS'}):
            result=r.assess({}); self.assertFalse(result['execution_authorized']); self.assertEqual(result['status'],'WAIT_LIVE_SECURITY_VERIFICATION')
    def test_invalid_contract(self):
        with patch.object(r,'inspect',side_effect=ValueError('INVALID_CONTRACT')), patch.object(r,'probe') as probe:
            with self.assertRaises(ValueError): r.assess({})
            probe.assert_not_called()
if __name__=='__main__': unittest.main()
