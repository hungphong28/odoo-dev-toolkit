import hashlib
import tempfile
import unittest
from agent_execution_contract import prepare
from agent_native_command import command
from agent_route import route
from provider_engine import ProviderStatus

class NativeTests(unittest.TestCase):
    def test_commands(self):
        with tempfile.TemporaryDirectory() as root:
            for provider, version in [('claude','2.1.353'),('antigravity','1.6.4')]:
                c=prepare(provider,root,0,'probe',hashlib.sha256(b'hello').hexdigest(),[])
                r=command(c,'hello',version)
                self.assertFalse(r['execution_authorized'])
                self.assertIn('plan',r['argv'])
                self.assertNotIn('hello',r['argv'])
                with self.assertRaises(ValueError): command(c,'changed',version)
                with self.assertRaises(ValueError): command(c,'hello','unknown')
    def test_no_legacy_fallback(self):
        r=route(dict(provider='claude',code='quota_exhausted',exit_code=1,source='verified_adapter'),{'gemini':ProviderStatus(True,True,True,True,True)},execution_state='exited',effects_reconciled=True)
        self.assertEqual(r['action'],'PREPARE_MANUAL_RECOVERY')
