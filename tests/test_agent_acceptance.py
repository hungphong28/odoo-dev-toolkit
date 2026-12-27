import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import agent_acceptance as a

class AcceptanceTests(unittest.TestCase):
    def test_both_providers_checked(self):
        with patch.object(a,'plan_from_source',return_value={'plan':True}), patch.object(a,'prepare',side_effect=lambda provider,*args:provider), patch.object(a,'assess',side_effect=[{'blockers':[]},{'blockers':['ROOT_RUNTIME']}]) as assess:
            r=a.acceptance('/tmp','/tmp',['orm'],'high','L')
            self.assertEqual(r['status'],'BLOCKED'); self.assertEqual(assess.call_count,2); self.assertFalse(r['execution_authorized'])
    def test_no_false_pass(self):
        with patch.object(a,'plan_from_source',return_value={}), patch.object(a,'prepare'), patch.object(a,'assess',return_value={'blockers':[]}):
            r=a.acceptance('/tmp','/tmp',[],'low','S'); self.assertEqual(r['status'],'WAIT_LIVE_SECURITY_VERIFICATION'); self.assertFalse(r['live_provider_verified']); self.assertFalse(r['runtime_verified'])
    def test_invalid_source_stops(self):
        with patch.object(a,'plan_from_source',side_effect=ValueError('bad source')), patch.object(a,'assess') as assess:
            with self.assertRaises(ValueError): a.acceptance('/tmp','/tmp',[],'low','S')
            assess.assert_not_called()
if __name__=='__main__': unittest.main()
