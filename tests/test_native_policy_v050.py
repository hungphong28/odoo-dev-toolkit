import unittest
from native_execution_v050 import decide_continuation
from task_continuity import TaskStore
from pathlib import Path
import tempfile
class NativePolicy(unittest.TestCase):
    def test_antigravity(self):
        s=dict(authenticated=True,live_verified=True,execution_authorized=True,scope_compatible=True,available=True,billing_mode='STARTER_QUOTA',credit_fallback_configured=False)
        self.assertEqual(decide_continuation('claude','CONFIRMED_QUOTA',{'antigravity':s},checkpoint_verified=True)['provider'],'antigravity')
        for k,v in [('credit_fallback_configured',True),('execution_authorized',False),('billing_mode','PAID_API')]:
            self.assertEqual(decide_continuation('claude','CONFIRMED_QUOTA',{'antigravity':dict(s,**{k:v})},checkpoint_verified=True)['action'],'WAIT_PROVIDER_AVAILABLE')
    def test_task(self):
        with tempfile.TemporaryDirectory() as d:
            t=TaskStore(Path(d)/'task'); t.initialize('max','fixture','a'*64,'b'*64,'claude'); t.handoff('antigravity','manual'); self.assertEqual(t.read()['provider'],'antigravity')
