import unittest
from test_project_execution_contract_v050 import ProjectExecutionContractTest as Fixture
from project_dispatch_boundary_v050 import prepare_scope, rehearse
from native_approval_v050 import fingerprint

class Test(unittest.TestCase):
    def setUp(self):
        self.f = Fixture('test_deterministic_plan')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
    def args(self):
        f=self.f; p=f.plan()
        return (p,p['plan_sha256'],f.binding,f.binding_hash,f.args,f.criteria)
    def test_scope(self):
        a=self.args(); s=prepare_scope(*a)
        self.assertNotEqual(s['scope']['bundle_sha256'],s['scope']['prompt_sha256'])
        with self.assertRaises(ValueError): fingerprint(s['scope'])
    def test_review(self):
        a=self.args(); s=prepare_scope(*a)
        for response in ('MAX_DISPATCH_OK 21','PASS','analysis'):
            r=rehearse(*a,s['scope_sha256'],response)
            self.assertEqual(r['status'],'REVIEW_REQUIRED')
            self.assertFalse(r['business_acceptance_verified'])
            self.assertFalse(r['provider_invoked'])
    def test_drift(self):
        a=self.args()
        with self.assertRaises(ValueError): rehearse(*a,'0'*64,'analysis')
    def test_empty(self):
        a=self.args(); s=prepare_scope(*a)
        with self.assertRaises(ValueError): rehearse(*a,s['scope_sha256'],'')
