import base64,json,subprocess,tempfile,unittest
from pathlib import Path
from task_continuity import TaskStore,hash_value
from shared_worktree import checkpoint_worktree
class WorktreeTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=Path(t.name)/'repo'; self.root.mkdir()
        self.git('init','-q'); self.git('config','user.name','QA'); self.git('config','user.email','qa@example.invalid')
        (self.root/'addon').mkdir(); self.p=self.root/'addon/a.py'; self.p.write_text('x=1\n'); self.git('add','.'); self.git('commit','-qm','base')
        self.store=TaskStore(Path(t.name)/'state'); self.store.initialize('demo','task',hash_value(self.git('rev-parse','HEAD').strip()),hash_value(['addon']),'claude')
    def git(self,*args): return subprocess.check_output(['git','-C',str(self.root),*args],text=True)
    def test_dirty_handoff(self):
        self.p.write_text('x=2\n'); self.git('add','.'); self.p.write_text('x=3\n'); (self.root/'addon/b.py').write_text('y=1\n')
        item=checkpoint_worktree(self.store,self.root,['addon'],0)
        data=json.loads(Path(item['evidence']).read_text())['worktree']; self.assertEqual(len(data['files']),2); self.assertIn(b'+x=2',base64.b64decode(data['staged_patch'])); self.assertEqual(base64.b64decode(data['files'][0]['content']),b'x=3\n')
        self.assertEqual(self.store.handoff('gemini','confirmed_quota',1)['revision'],2)
    def test_scope(self):
        (self.root/'outside').write_text('x'); self.assertRaises(ValueError,checkpoint_worktree,self.store,self.root,['addon'],0)
    def test_stale(self):
        self.assertRaises(RuntimeError,checkpoint_worktree,self.store,self.root,['addon'],1)
    def test_symlink(self):
        (self.root/'addon/link').symlink_to('/etc/passwd'); self.assertRaises(ValueError,checkpoint_worktree,self.store,self.root,['addon'],0)
    def test_deleted(self):
        self.p.unlink(); item=checkpoint_worktree(self.store,self.root,['addon'],0); self.assertFalse(json.loads(Path(item['evidence']).read_text())['worktree']['files'][0]['exists'])
    def test_restore_roundtrip(self):
        from shared_worktree import restore_worktree,capture
        self.p.write_text('x=2\n'); self.git('add','.'); self.p.write_text('x=3\n'); (self.root/'addon/b.py').write_text('y=1\n')
        checkpoint_worktree(self.store,self.root,['addon'],0)
        self.store.handoff('gemini','confirmed_quota',1)
        dest=self.root.parent/'restored'
        result=restore_worktree(self.store,self.root,dest,['addon'],2)
        self.assertFalse(result['execution_authorized']); self.assertEqual(capture(dest,['addon']),capture(self.root,['addon']))
    def test_restore_existing_rejected(self):
        from shared_worktree import restore_worktree
        checkpoint_worktree(self.store,self.root,['addon'],0)
        self.assertRaises(ValueError,restore_worktree,self.store,self.root,self.root,['addon'],1)
    def test_integrated_handoff_deleted_and_staged(self):
        from shared_handoff import prepare,receive
        from shared_worktree import capture
        self.p.unlink(); self.git('add','-u')
        (self.root/'addon/new.py').write_text('new=1\n')
        result=prepare(self.store,self.root,['addon'],0,'gemini','confirmed_quota')
        dest=self.root.parent/'received'
        self.assertRaises(ValueError,receive,self.store,self.root,dest,['addon'],result['revision'],'claude')
        received=receive(self.store,self.root,dest,['addon'],result['revision'],'gemini')
        self.assertEqual(capture(dest,['addon']),capture(self.root,['addon']))
        self.assertFalse(received['context']['execution_authorized'])
        self.assertFalse((dest/'addon/a.py').exists())
    def test_binary_fails_closed(self):
        (self.root/'addon/b.bin').write_bytes(b'\xff\x00')
        self.assertRaises(ValueError,checkpoint_worktree,self.store,self.root,['addon'],0)
    def test_approved_binary_and_context_roundtrip(self):
        from shared_handoff import prepare,receive
        from shared_worktree import capture
        binary=self.root/'addon/b.bin'; binary.write_bytes(b'\xff\x00stage')
        self.git('add','.')
        binary.write_bytes(b'\xff\x00working')
        context=dict(objective='Fix addon',decisions=['Use native ORM'],completed=[],pending=['QA'],issues=[],tests=[],reviews=[],next_action='Run QA')
        result=prepare(self.store,self.root,['addon'],0,'gemini','confirmed_quota',context=context,binary_paths=['addon/b.bin'])
        dest=self.root.parent/'binary-restored'
        received=receive(self.store,self.root,dest,['addon'],result['revision'],'gemini')
        self.assertEqual(received['shared_context'],context)
        self.assertFalse(received['external_transfer_authorized'])
        self.assertEqual(capture(dest,['addon'],['addon/b.bin']),capture(self.root,['addon'],['addon/b.bin']))

    def test_invalid_context_blocks_handoff(self):
        from shared_handoff import prepare
        with self.assertRaises(ValueError):
            prepare(self.store,self.root,['addon'],0,'gemini','confirmed_quota',context={'objective':'incomplete'})
        self.assertEqual(self.store.read()['revision'],0)

    def test_atomic_handoff_rejection(self):
        from shared_handoff import prepare
        before=self.store.read()
        self.assertRaises(ValueError,prepare,self.store,self.root,['addon'],0,'claude','confirmed_quota')
        self.assertEqual(self.store.read(),before)
    def test_atomic_handoff_single_revision(self):
        from shared_handoff import prepare
        result=prepare(self.store,self.root,['addon'],0,'gemini','confirmed_quota')
        self.assertEqual(result['revision'],1)
        state=self.store.read()
        self.assertEqual(state['provider'],'gemini')
        self.assertEqual(len(state['checkpoints']),1)
    def test_interrupted_handoff_evidence_inventory(self):
        from shared_handoff import prepare
        from shared_worktree import reconcile_source_evidence
        from unittest.mock import patch
        with patch.object(self.store,'handoff',side_effect=OSError('simulated interruption')):
            self.assertRaises(OSError,prepare,self.store,self.root,['addon'],0,'gemini','confirmed_quota')
        report=reconcile_source_evidence(self.store,0)
        self.assertEqual(len(report['orphaned']),1)
        self.assertEqual(report['invalid'],[])
        self.assertTrue(Path(report['orphaned'][0]).exists())
        self.assertEqual(self.store.read()['provider'],'claude')
    def test_reconcile_committed_and_tampered(self):
        from shared_handoff import prepare
        from shared_worktree import reconcile_source_evidence
        prepare(self.store,self.root,['addon'],0,'gemini','confirmed_quota')
        self.assertEqual(reconcile_source_evidence(self.store,1)['orphaned'],[])
        path=Path(self.store.read()['checkpoints'][0]['evidence']); path.write_text('tampered')
        self.assertEqual(reconcile_source_evidence(self.store,1)['invalid'],[str(path)])
    def test_executable_roundtrip(self):
        from shared_worktree import restore_worktree
        self.p.chmod(0o755)
        checkpoint_worktree(self.store,self.root,['addon'],0)
        dest=self.root.parent/'restored'
        restore_worktree(self.store,self.root,dest,['addon'],1)
        self.assertTrue((dest/'addon/a.py').stat().st_mode & 0o100)
    def test_process_kill_before_state_commit(self):
        import os, signal, sys
        from shared_worktree import reconcile_source_evidence
        code = '''import os, signal, sys
from task_continuity import TaskStore
from shared_handoff import prepare
store=TaskStore(sys.argv[1])
def die(*a, **kw): os.kill(os.getpid(), signal.SIGKILL)
store.handoff=die
prepare(store,sys.argv[2],['addon'],0,'gemini','confirmed_quota')
'''
        self.p.write_text('x=9\n')
        result=subprocess.run([sys.executable,'-c',code,str(self.store.root),str(self.root)],env=dict(os.environ,PYTHONPATH=str(Path(__file__).resolve().parents[1]/'lib')),timeout=20)
        self.assertEqual(result.returncode,-signal.SIGKILL)
        report=reconcile_source_evidence(self.store,0)
        self.assertEqual(len(report['orphaned']),1)
        self.assertEqual(self.store.read()['provider'],'claude')
        self.assertEqual(self.p.read_text(),'x=9\n')
        from shared_handoff import prepare,receive
        prepare(self.store,self.root,['addon'],0,'gemini','confirmed_quota')
        dest=self.root.parent/'recovered'
        receive(self.store,self.root,dest,['addon'],1,'gemini')
        self.assertEqual((dest/'addon/a.py').read_text(),'x=9\n')
