import unittest
from agent_route import route
from provider_engine import ProviderStatus

class Routing(unittest.TestCase):
    def run_route(self, provider='claude', code='quota_exhausted', **kwargs):
        status = ProviderStatus(True,True,True,True,True,False)
        opts = dict(execution_state='exited', effects_reconciled=True)
        opts.update(kwargs)
        return route(dict(provider=provider, code=code, exit_code=1, source='verified_adapter'), {'claude':status,'antigravity':status,'codex':status}, **opts)
    def test_quota(self):
        r=self.run_route(); self.assertEqual(r['target'],'antigravity'); self.assertFalse(r['execution_authorized']); self.assertFalse(r['approval_inherited'])
    def test_end(self): self.assertEqual(self.run_route('antigravity')['action'],'PREPARE_MANUAL_RECOVERY')
    def test_unknown_execution(self): self.assertEqual(self.run_route(execution_state='unknown')['action'],'RECONCILE')
    def test_effects(self): self.assertEqual(self.run_route(effects_reconciled=False)['action'],'RECONCILE')
    def test_auth(self): self.assertEqual(self.run_route(code='authentication_failed')['action'],'STOP')
    def test_approval(self): self.assertEqual(self.run_route(approval_pending=True)['action'],'WAIT_APPROVAL')
    def test_transient(self): self.assertEqual(self.run_route(code='rate_limited',retries=3)['action'],'WAIT')
    def test_outage(self): self.assertEqual(self.run_route(code='service_unavailable',retries=3)['target'],'antigravity')
    def test_paid(self):
        r=route(dict(provider='claude',code='quota_exhausted',exit_code=1,source='verified_adapter'),{'antigravity':ProviderStatus(True,True,True,True,True,True)},execution_state='exited',effects_reconciled=True)
        self.assertEqual(r['action'],'PREPARE_MANUAL_RECOVERY')
