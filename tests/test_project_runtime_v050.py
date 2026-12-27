import unittest
from unittest.mock import patch
from test_project_execution_contract_v050 import ProjectExecutionContractTest as Fixture
from native_authority_v050 import Authority
from native_approval_v050 import ApprovalStore, fingerprint
from native_persistent_orchestrator_v050 import Orchestrator
from project_runtime_v050 import scope_for,run_fixture,status

class Test(unittest.TestCase):
    def setUp(self):
        self.f=Fixture('test_deterministic_plan'); self.f.setUp(); self.addCleanup(self.f.doCleanups)
        for name,cls in [('authority',Authority),('store',ApprovalStore),('journal',Orchestrator)]:
            obj=cls(self.f.root/(name+'.sqlite')); setattr(self,name,obj); self.addCleanup(obj.close)
    def args(self):
        f=self.f; p=f.plan(); return p,p['plan_sha256'],f.binding,f.binding_hash,f.args,f.criteria
    def setup_scope(self):
        args=self.args(); s=scope_for(*args); return args,s,fingerprint(s)
    def run_one(self,response='PASS'):
        args,s,h=self.setup_scope(); key=self.authority.issue(s,'APPROVE PROJECT FIXTURE'); return s,run_fixture(self.authority,self.store,self.journal,key,s,h,args,response)
    def test_review(self):
        s,r=self.run_one(); self.assertEqual(status(self.store,self.journal,s),'REVIEW_REQUIRED'); self.assertFalse(r['business_acceptance_verified'])
    def test_provider_scopes(self):
        for provider in ('codex','claude','antigravity'):
            self.f.fixture.provider=provider; self.f.reset_binding()
            _,s,_=self.setup_scope(); self.assertEqual(s['provider'],provider)
    def test_wrong_confirmation(self):
        _,s,_=self.setup_scope()
        with self.assertRaises(PermissionError): self.authority.issue(s,'APPROVE NATIVE MODEL')
    def test_drift(self):
        args,s,h=self.setup_scope(); key=self.authority.issue(s,'APPROVE PROJECT FIXTURE')
        with self.assertRaises(ValueError): run_fixture(self.authority,self.store,self.journal,key,s,'0'*64,args,'PASS')
        self.assertEqual(status(self.store,self.journal,s),'NOT_STARTED')
    def test_uncertain(self):
        args,s,h=self.setup_scope(); key=self.authority.issue(s,'APPROVE PROJECT FIXTURE')
        with patch.object(self.store,'finish',side_effect=RuntimeError('fixture')):
            with self.assertRaises(RuntimeError): run_fixture(self.authority,self.store,self.journal,key,s,h,args,'PASS')
        self.assertEqual(status(self.store,self.journal,s),'RECONCILE_SIDE_EFFECTS')
    def test_replay(self):
        args,s,h=self.setup_scope(); key=self.authority.issue(s,'APPROVE PROJECT FIXTURE'); run_fixture(self.authority,self.store,self.journal,key,s,h,args,'PASS')
        with self.assertRaises(PermissionError): run_fixture(self.authority,self.store,self.journal,key,s,h,args,'PASS')
    def test_legacy_rejected(self):
        _,s,_=self.setup_scope()
        with self.assertRaisesRegex(ValueError,'legacy scope only'): self.authority.execute('',s,'',None,None,None,None)
        with self.assertRaisesRegex(ValueError,'legacy scope only'): self.journal.run(s,'',None)
