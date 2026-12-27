import unittest,tempfile,pathlib,hashlib,sqlite3
from native_persistent_orchestrator_v050 import Orchestrator
class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=pathlib.Path(self.tmp.name)/'journal'; self.o=Orchestrator(self.path)
        self.scope=dict(task='task',provider='codex',bundle_sha256=hashlib.sha256(b'hello').hexdigest(),runner_sha256='a'*64,mode='INLINE_READ_ONLY')
    def tearDown(self): self.o.close(); self.tmp.cleanup()
    def run_ok(self): return self.o.run(self.scope,'hello',lambda *a:'PASSED')
    def test_success(self): self.assertEqual(self.run_ok(),'PASSED'); self.assertEqual(self.o.status('task')[0]['state'],'FINISHED')
    def test_duplicate(self):
        self.run_ok()
        with self.assertRaises(sqlite3.IntegrityError): self.run_ok()
    def test_live_denied(self):
        with self.assertRaises(ValueError): self.o.run(self.scope,'hello',lambda *a:self.fail(),mode='LIVE')
    def test_drift(self):
        with self.assertRaises(ValueError): self.o.run(self.scope,'wrong',lambda *a:self.fail())
    def test_restart(self):
        with self.assertRaises(RuntimeError): self.o.run(self.scope,'hello',lambda *a:(_ for _ in ()).throw(RuntimeError()))
        self.o.close(); self.o=Orchestrator(self.path)
        self.assertEqual(self.o.plan('task','codex','CONFIRMED_QUOTA',{})['action'],'RECONCILE_SIDE_EFFECTS')
        self.scope['provider']='claude'
        with self.assertRaises(sqlite3.IntegrityError): self.run_ok()
    def test_failed(self): self.assertEqual(self.o.run(self.scope,'hello',lambda *a:'FAILED'),'FAILED')
