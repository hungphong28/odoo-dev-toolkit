import unittest
from native_failover_v050 import next_step
class Failover(unittest.TestCase):
    def plan(self,failure='CONFIRMED_QUOTA',state='FINISHED',**kw):
        states={'claude':dict(authenticated=True,live_verified=True,execution_authorized=True,scope_compatible=True,available=True,billing_mode='SUBSCRIPTION')}
        return next_step('codex',failure,states,approval_state=state,checkpoint_verified=kw.pop('checkpoint_verified',True),**kw)
    def test_quota(self):
        self.assertEqual(self.plan()['action'],'FAILOVER_PROVIDER'); self.assertFalse(self.plan()['execution_authorized'])
    def test_reserved(self): self.assertEqual(self.plan(state='RESERVED')['action'],'RECONCILE_RESERVATION')
    def test_running(self): self.assertEqual(self.plan(state='RUNNING')['action'],'RECONCILE_SIDE_EFFECTS')
    def test_active(self): self.assertEqual(self.plan(active_job=True)['action'],'WAIT_ACTIVE_JOB')
    def test_security(self): self.assertEqual(self.plan('SECURITY_DENIED')['action'],'STOP_SECURITY')
    def test_business(self): self.assertEqual(self.plan('QA_FAILED')['action'],'DEBUG_CURRENT_TASK')
    def test_checkpoint(self): self.assertEqual(self.plan(checkpoint_verified=False)['action'],'CREATE_CHECKPOINT')
    def test_transient(self): self.assertEqual(self.plan('TRANSIENT_ERROR')['action'],'RETRY_CURRENT_PROVIDER')
    def test_exhausted(self): self.assertEqual(self.plan(attempted=('claude',))['action'],'WAIT_PROVIDER_AVAILABLE')
    def test_unknown(self): self.assertEqual(self.plan('unexpected EOF')['action'],'STOP_UNCLASSIFIED_ERROR')
