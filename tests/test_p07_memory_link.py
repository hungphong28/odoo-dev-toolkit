import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
import project_live_cli_v050 as c
import p07_memory_link_v050 as link
from task_continuity import TaskStore

class MemoryLink(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.calls=0
        real=c._native_lifecycle
        def native(root,action,provider,confirmation=None):
            if action!='run':
                issue=c.Authority.issue
                def fixture_issue(a,scope,confirmation):
                    with patch('native_authority_v050.os.getuid',return_value=0): return issue(a,scope,confirmation)
                with patch.object(c.Authority,'issue',fixture_issue): return real(root,action,provider,confirmation)
            self.calls+=1
            scope,prompt=c.plan_for(provider); job=root/provider
            with ExitStack() as stack:
                a=c.Authority(root/'authority.sqlite'); stack.callback(a.close)
                s=c.ApprovalStore(root/'approval.sqlite'); stack.callback(s.close)
                j=c.Orchestrator(root/'journal.sqlite'); stack.callback(j.close)
                l=c.ExecutionLedger(root/'ledger.sqlite'); stack.callback(l.close)
                def invoke(release):
                    release()
                    return dict(provider=provider,execution_kind='LIVE',status='SUCCEEDED',
                        workspace_kind='SYNTHETIC',workspace_write=False,api_key_mode=False,
                        execution_id=provider+'-fixture',session_id=provider+'-fixture'), 'MAX_PROJECT_RESULT 42'
                return c.execute(a,s,j,l,c.read(job/'grant.json')['key'],scope,prompt,job,invoke)
        self.addCleanup(patch.stopall); patch.object(c,'_native_lifecycle',side_effect=native).start()
        self.call('plan'); self.call('approve',confirmation=c.CONFIRM)
        self.d=self.root/'codex/continuity'; self.store=TaskStore(self.d)
    def call(self,action,provider='codex',confirmation=None):
        return c.lifecycle(self.root,action,provider,confirmation)
    def latest(self,provider='codex'):
        state=TaskStore(self.root/provider/'continuity').read()
        return c.read(Path([x for x in state['checkpoints'] if Path(x['evidence']).name.startswith('memory-view-')][-1]['evidence']))
    def test_success_and_resume(self):
        self.assertTrue(self.call('run')['synthetic_acceptance'])
        view=self.latest()
        self.assertTrue(c.verify(view)); self.assertEqual(len(view['execution']),2)
        self.assertEqual(len(view['session']),2); self.assertEqual(len(view),6)
        revision=self.store.read()['revision']
        for _ in range(2): self.assertEqual(self.call('resume')['action'],'REVIEW_NEXT_GATE')
        self.assertEqual(self.store.read()['revision'],revision); self.assertEqual(self.calls,1)
    def test_crash_after_reconcile(self):
        real=c.sync
        def interrupt(root,provider,**kw):
            if any(v['state']=='RECONCILED' for v in self.store.read().get('jobs',{}).values()):
                raise RuntimeError('fixture interruption')
            return real(root,provider,**kw)
        with patch.object(c,'sync',side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError,'interruption'): self.call('run')
        self.assertEqual(self.call('resume')['action'],'REVIEW_NEXT_GATE')
        self.assertEqual(len(self.latest()['execution']),2); self.assertEqual(self.calls,1)
    def test_handoff_all_targets(self):
        self.call('run')
        for p in ('claude','antigravity'):
            self.call('plan',p)
            r=link.handoff(self.root,'codex',p)
            self.assertFalse(r['execution_authorized']); self.assertFalse(r['approval_inherited'])
            self.assertNotEqual(r['source_scope'],r['target_scope'])
            self.assertFalse((self.root/p/'grant.json').exists())
            self.assertEqual(self.call('status',p)['action'],'WAIT_APPROVAL')
            self.assertEqual(len(self.latest(p)['task']),2)
            s=TaskStore(self.root/p/'continuity'); rev=s.read()['revision']
            self.assertEqual(link.handoff(self.root,'codex',p),r)
            self.assertEqual(s.read()['revision'],rev)
            before=s.read()['revision']
            with self.assertRaises(FileNotFoundError): self.call('run',p)
            self.assertEqual(s.read()['revision'],before)
            self.assertFalse((self.root/p/'continuity/process.json').exists())
        self.assertEqual(self.calls,1)
    def test_handoff_requires_recovery(self):
        self.call('plan','claude')
        with self.assertRaisesRegex(ValueError,'RECOVERY_NOT_VERIFIED'): link.handoff(self.root,'codex','claude')
    def test_nested_receipt_drift(self):
        self.call('run'); self.call('plan','claude'); link.handoff(self.root,'codex','claude')
        (self.root/'codex/response.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'RECOVERY_EVIDENCE_DRIFT'): self.call('resume')
        with self.assertRaisesRegex(ValueError,'RECOVERY_EVIDENCE_DRIFT'): self.call('approve','claude',c.CONFIRM)
        self.assertFalse((self.root/'claude/grant.json').exists())
    def test_handoff_rejects_existing_grant(self):
        self.call('run'); self.call('plan','claude'); self.call('approve','claude',c.CONFIRM)
        with self.assertRaisesRegex(ValueError,'HANDOFF_TARGET_ALREADY_ACTIVE'): link.handoff(self.root,'codex','claude')
    def test_event_write_before_checkpoint(self):
        real=TaskStore.checkpoint
        def broken(store,kind,path,revision):
            if Path(path).name=='memory-event-RUN_INTENT.json':
                raise RuntimeError('fixture interruption')
            return real(store,kind,path,revision)
        with patch.object(TaskStore,'checkpoint',broken):
            with self.assertRaisesRegex(RuntimeError,'interruption'): link.sync(self.root,'codex',intent=True)
        self.assertEqual(self.calls,0)
        link.sync(self.root,'codex',intent=True)
        self.assertEqual(len(list(self.d.glob('memory-event-*'))),1)
        self.assertEqual(len(self.latest()['session']),1)
