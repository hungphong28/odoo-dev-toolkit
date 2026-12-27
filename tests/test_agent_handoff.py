import tempfile, subprocess, unittest
from pathlib import Path
from task_continuity import TaskStore, hash_value
from provider_engine import ProviderStatus
from agent_handoff import transition

class HandoffTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=Path(t.name)/'repo'; self.root.mkdir()
        def git(*args): return subprocess.check_output(['git','-C',str(self.root),*args],text=True).strip()
        git('init','-q'); git('config','user.name','QA'); git('config','user.email','qa@example.invalid')
        (self.root/'addon').mkdir(); self.file=self.root/'addon/a.py'; self.file.write_text('x=1\n'); git('add','.'); git('commit','-qm','base')
        self.store=TaskStore(Path(t.name)/'state'); self.store.initialize('demo','task',hash_value(git('rev-parse','HEAD')),hash_value(['addon']),'claude')
        self.context=dict(objective='Fix addon',decisions=[],completed=[],pending=['QA'],issues=[],tests=[],reviews=[],next_action='Run QA')
        self.status={'antigravity':ProviderStatus(True,True,True,True,True,False)}
    def run_route(self, provider='claude', statuses=None, **kw):
        opts=dict(context=self.context,execution_state='exited',effects_reconciled=True); opts.update(kw)
        return transition(self.store,self.root,['addon'],self.store.read()['revision'],dict(provider=provider,source='verified_adapter',code='quota_exhausted',exit_code=1),self.status if statuses is None else statuses,**opts)
    def test_handoff(self):
        self.file.write_text('x=2\n'); r=self.run_route(); self.assertEqual(r['action'],'PROPOSE_HANDOFF'); self.assertEqual(self.store.read()['provider'],'antigravity'); self.assertFalse(r['execution_authorized'])
    def test_manual(self):
        r=self.run_route(statuses={}); self.assertEqual(r['action'],'PREPARE_MANUAL_RECOVERY'); self.assertFalse(r['external_transfer_authorized']); self.assertEqual(self.store.read()['provider'],'claude')
    def test_unresolved(self):
        self.store.job_start('job',0); self.assertEqual(self.run_route()['action'],'RECONCILE'); self.assertEqual(self.store.read()['provider'],'claude')
    def test_mismatch(self):
        with self.assertRaises(ValueError): self.run_route(provider='antigravity')
    def test_approval(self):
        self.assertEqual(self.run_route(approval_pending=True)['action'],'WAIT_APPROVAL'); self.assertEqual(self.store.read()['revision'],0)
    def test_context(self):
        with self.assertRaises(ValueError): self.run_route(context={})
        self.assertEqual(self.store.read()['revision'],0)
