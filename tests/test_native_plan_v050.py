import unittest,tempfile, pathlib,runpy,hashlib
from task_continuity import TaskStore
from native_execution_v050 import decide_continuation
class Orchestration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=pathlib.Path(self.tmp.name)
        self.cli=runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1]/'bin/max-native-plan'))
    def test_bundle(self):
        p=self.root/'source.py'; p.write_text("x='quoted'\n")
        b=self.cli['bundle'](self.root,['source.py']); self.assertEqual(b['source.py']['sha256'],hashlib.sha256(p.read_bytes()).hexdigest())
        self.assertEqual(b['source.py']['content'],p.read_text())
    def test_reject_paths(self):
        p=self.root/'x'; p.write_text('x'); (self.root/'link').symlink_to(p)
        for names in [['../x'],['link'],['x','x'],[str(p)]]:
            with self.assertRaises(ValueError): self.cli['bundle'](self.root,names)
    def test_limit(self):
        (self.root/'x').write_bytes(b'x'*1048577)
        with self.assertRaises(ValueError): self.cli['bundle'](self.root,['x'])
    def test_plan_no_authority(self):
        t=TaskStore(self.root/'task'); t.initialize('max','fixture','a'*64,'b'*64,'codex'); before=t.read()
        for failure in ['CONFIRMED_QUOTA','SUCCESS','QA_FAILED','SECURITY_DENIED']:
            r=self.cli['plan'](self.root/'task',failure); self.assertFalse(r['execution_authorized']); self.assertEqual(r['decision']['action'],'WAIT_APPROVAL')
        self.assertEqual(before,t.read())
    def test_router(self):
        s=dict(authenticated=True,live_verified=True,execution_authorized=True,scope_compatible=True,available=True,billing_mode='STARTER_QUOTA',credit_fallback_configured=False)
        self.assertEqual(decide_continuation('claude','CONFIRMED_QUOTA',{'antigravity':s},checkpoint_verified=True)['provider'],'antigravity')
        self.assertEqual(decide_continuation('claude','CONFIRMED_QUOTA',{'antigravity':s},checkpoint_verified=True,active_job=True)['action'],'WAIT_ACTIVE_JOB')
