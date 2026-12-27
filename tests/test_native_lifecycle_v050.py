import unittest,tempfile,sqlite3
from pathlib import Path
from native_lifecycle_v050 import Journal,next_plan
class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p=Path(self.tmp.name)/'journal'; self.j=Journal(self.p); self.addCleanup(self.j.close); self.s=dict(mode='SIMULATED',provider='codex',task='fixture',live=False); self.a='a'*64
    def test_reuse(self):
        self.j.reserve(self.a,self.s,'fixture','codex'); self.j.start(self.a,self.s); self.j.finish(self.a,dict(mode='SIMULATED',outcome='SUCCESS'))
        with self.assertRaises(sqlite3.IntegrityError): self.j.reserve(self.a,self.s,'fixture','codex')
    def test_active(self):
        self.j.reserve(self.a,self.s,'fixture','codex')
        with self.assertRaises(sqlite3.IntegrityError): self.j.reserve('b'*64,self.s,'fixture','codex')
    def test_scope(self):
        self.j.reserve(self.a,self.s,'fixture','codex')
        with self.assertRaises(ValueError): self.j.start(self.a,dict(self.s,task='other'))
    def test_restart(self):
        self.j.reserve(self.a,self.s,'fixture','codex'); self.j.start(self.a,self.s); j=Journal(self.p)
        try:
            self.assertTrue(j.status(self.a)['reconcile_required']); self.assertFalse(j.status(self.a)['execution_authorized'])
            with self.assertRaises(ValueError): j.start(self.a,self.s)
        finally: j.close()
    def test_live_denied(self):
        with self.assertRaises(ValueError): self.j.reserve(self.a,dict(self.s,live=True),'fixture','codex')
    def test_finish_without_start(self):
        self.j.reserve(self.a,self.s,'fixture','codex')
        with self.assertRaises(ValueError): self.j.finish(self.a,dict(mode='SIMULATED',outcome='SUCCESS'))
    def test_policy(self):
        self.assertEqual(next_plan('codex','CONFIRMED_QUOTA',active=True)['decision']['action'],'WAIT_ACTIVE_JOB'); self.assertFalse(next_plan('codex','CONFIRMED_QUOTA')['execution_authorized'])
