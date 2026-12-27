import unittest,tempfile,sqlite3
from pathlib import Path
from native_approval_v050 import ApprovalStore
class Approval(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.path=Path(self.tmp.name)/'db'; self.j=ApprovalStore(self.path); self.addCleanup(self.j.close); self.a='a'*64; self.s=dict(task='fixture',provider='codex',bundle_sha256='b'*64,runner_sha256='c'*64,mode='INLINE_READ_ONLY')
    def test_single_use(self):
        self.j.reserve(self.a,self.s); self.j.start(self.a,self.s); self.j.finish(self.a,'d'*64)
        with self.assertRaises(sqlite3.IntegrityError): self.j.reserve(self.a,self.s)
    def test_scope(self):
        self.j.reserve(self.a,self.s)
        for k,v in [('provider','claude'),('bundle_sha256','e'*64),('runner_sha256','f'*64),('task','other')]:
            with self.assertRaises(ValueError): self.j.start(self.a,dict(self.s,**{k:v}))
    def test_restart(self):
        self.j.reserve(self.a,self.s); self.j.start(self.a,self.s); j=ApprovalStore(self.path)
        try:
            self.assertTrue(j.status(self.a)['reconcile_required'])
            with self.assertRaises(ValueError): j.start(self.a,self.s)
            with self.assertRaises(sqlite3.IntegrityError): j.reserve('f'*64,self.s)
        finally: j.close()
    def test_no_authority(self):
        self.j.reserve(self.a,self.s); self.assertFalse(self.j.status(self.a)['execution_authorized'])
    def test_invalid_mode(self):
        with self.assertRaises(ValueError): self.j.reserve(self.a,dict(self.s,mode='PROD'))
    def test_finish_without_start(self):
        self.j.reserve(self.a,self.s)
        with self.assertRaises(ValueError): self.j.finish(self.a,'d'*64)
