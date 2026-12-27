import tempfile, unittest
from pathlib import Path
from task_continuity import TaskStore, GATES, hash_value

class PersistentCheckpointTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root=Path(t.name); self.s=TaskStore(self.root/'state')
        self.b=hash_value('base'); self.c=hash_value('scope'); self.i=hash_value('input')
        self.s.initialize('MAX','task',self.b,self.c,'codex')
        self.e=self.root/'evidence'; self.e.write_text('operator evidence')
        self.inputs=dict.fromkeys(GATES,self.i)
    def resume(self): return self.s.strict_resume(self.b,self.c,self.inputs)
    def test_checkpoint_reopen(self):
        self.s.checkpoint('decision',self.e,0)
        self.assertEqual(TaskStore(self.root/'state').read()['checkpoints'][0]['kind'],'decision')
    def test_stale(self):
        self.s.checkpoint('lesson',self.e,0)
        with self.assertRaises(RuntimeError): self.s.job_start('job',0)
    def test_job_blocks(self):
        self.s.job_start('job',0)
        self.assertEqual(self.resume()['action'],'RECONCILE_SIDE_EFFECTS')
        with self.assertRaises(RuntimeError): self.s.handoff('claude','confirmed_quota')
        with self.assertRaises(RuntimeError): self.s.record_gate('safety','PASS',0,self.e,self.i)
        with self.assertRaises(RuntimeError): self.s.job_start('other',1)
    def test_reconcile(self):
        self.s.job_start('job',0); self.s.job_reconcile('job',self.e,1)
        self.assertEqual(self.resume()['action'],'REVIEW_NEXT_GATE')
        self.assertFalse(self.resume()['execution_authorized'])
        self.s.handoff('claude','confirmed_quota')
        with self.assertRaises(RuntimeError): self.s.job_start('job',3)
    def test_tamper(self):
        self.s.job_start('job',0); self.s.job_reconcile('job',self.e,1)
        self.e.write_text('changed')
        self.assertEqual(self.resume()['action'],'RECONCILE_SIDE_EFFECTS')
    def test_input_drift(self):
        self.s.record_gate('safety','PASS',0,self.e,self.i)
        self.assertEqual(self.resume()['verified_gates'],['safety'])
        self.inputs['safety']=hash_value('changed')
        self.assertEqual(self.resume()['verified_gates'],[])
    def test_scope_drift(self):
        self.assertEqual(self.s.strict_resume(hash_value('other'),self.c,self.inputs)['action'],'STOP_SCOPE_DRIFT')
    def test_missing_inputs(self):
        with self.assertRaises(ValueError): self.s.strict_resume(self.b,self.c,{})
