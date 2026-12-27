import unittest
from native_orchestration_v050 import orchestrate
class Test(unittest.TestCase):
    def run_case(self, failures, **extra):
        states={p:dict(authenticated=True,live_verified=True,execution_authorized=True,scope_compatible=True,available=True,billing_mode='SUBSCRIPTION') for p in ('codex','claude')}
        calls=[]
        def observe(p):
            calls.append(p)
            return dict(mode='SIMULATED',failure=failures[p],approval_state='FINISHED',**extra)
        result=orchestrate('codex',states,observe,lambda p,e:True)
        self.assertEqual(result['attempted'],calls); self.assertFalse(result['execution_authorized']); return result
    def test_chain(self): self.assertEqual(self.run_case({'codex':'CONFIRMED_QUOTA','claude':'SUCCESS'})['attempted'],['codex','claude'])
    def test_exhausted(self): self.assertEqual(self.run_case({'codex':'CONFIRMED_QUOTA','claude':'CONFIRMED_QUOTA'})['action'],'WAIT_PROVIDER_AVAILABLE')
    def test_active(self): self.assertEqual(self.run_case({'codex':'CONFIRMED_QUOTA'},active_job=True)['action'],'WAIT_ACTIVE_JOB')
    def test_security(self): self.assertEqual(self.run_case({'codex':'SECURITY_DENIED'})['action'],'STOP_SECURITY')
    def test_unknown(self): self.assertEqual(self.run_case({'codex':'unexpected EOF'})['action'],'STOP_UNCLASSIFIED_ERROR')
    def test_live_denied(self):
        with self.assertRaises(ValueError): orchestrate('codex',{},lambda p:{'mode':'LIVE'},lambda p,e:True)
