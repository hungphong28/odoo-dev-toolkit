import unittest
from project_auth_continuity_v050 import authentication_decision as decide
class Test(unittest.TestCase):
    def setUp(self):
        self.r=dict(type='result',is_error=True,result='Failed to authenticate. API Error: 401 OAuth access token has expired. Re-authenticate to continue.',usage=dict(input_tokens=0,output_tokens=0,cache_creation_input_tokens=0,cache_read_input_tokens=0))
        self.s=dict(Running=False,Status='exited',ExitCode=1,OOMKilled=False)
    def check(self,expected,**kw):
        d=decide(self.r,self.s,**kw); self.assertEqual(d['action'],expected); self.assertFalse(d['execution_authorized']); self.assertFalse(d['automatic_retry'])
    def test_expired(self): self.check('WAIT_AUTHENTICATION',release_verified=True)
    def test_auth(self): self.check('WAIT_RETRY_APPROVAL',release_verified=True,authentication_verified=True)
    def test_approval(self): self.check('RECONCILE_AND_PREPARE_NEW_GRANT',release_verified=True,authentication_verified=True,retry_approved=True)
    def test_active(self): self.check('WAIT_ACTIVE_JOB',active_job=True,recovered=True)
    def test_recovered(self): self.check('CONTINUE_NEXT_GATE',recovered=True)
    def test_missing_release(self): self.check('RECONCILE_SIDE_EFFECTS')
    def test_usage(self):
        self.r['usage']['input_tokens']=1; self.check('RECONCILE_SIDE_EFFECTS',release_verified=True)
    def test_unknown(self):
        self.r['result']='401'; self.check('RECONCILE_SIDE_EFFECTS',release_verified=True)
