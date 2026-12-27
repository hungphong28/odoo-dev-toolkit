import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from task_continuity import TaskStore
from native_execution_v050 import ExecutionLedger
from integrated_execution import reconcile, continuation

class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        self.store=TaskStore(root/'task'); self.store.initialize('max','p06152','a'*64,'b'*64,'codex')
        self.ledger=ExecutionLedger(root/'ledger.db'); self.addCleanup(self.ledger.close)
        self.record=dict(execution_id='fixture',provider='codex',session_id='fixture',events_sha256='c'*64,execution_kind='LIVE',usage=dict(input_tokens=10,output_tokens=2))
    def test_link(self):
        self.assertEqual(reconcile(self.store,self.ledger,self.record,0),'LINKED'); self.assertEqual(self.store.read()['gates'],{})
    def test_replay(self):
        reconcile(self.store,self.ledger,self.record,0); self.assertEqual(reconcile(self.store,self.ledger,self.record,0),'REUSED'); self.assertEqual(self.ledger.totals()['execution_count'],1)
    def test_crash(self):
        with patch.object(self.store,'_save',side_effect=OSError('fixture')):
            with self.assertRaises(OSError): reconcile(self.store,self.ledger,self.record,0)
        self.assertEqual(self.store.read()['revision'],0); reconcile(self.store,self.ledger,self.record,0); self.assertEqual(self.ledger.totals()['execution_count'],1)
    def test_stale(self):
        with self.assertRaises(ValueError): reconcile(self.store,self.ledger,self.record,1)
        self.assertEqual(self.ledger.totals()['execution_count'],0)
    def test_wait(self):
        result=continuation(self.store,dict(provider='codex',source='verified_adapter',code='quota_exhausted',exit_code=1),{},execution_state='exited',effects_reconciled=True)
        self.assertEqual(result['action'],'WAIT'); self.assertFalse(result['execution_authorized'])
    def test_running(self):
        result=continuation(self.store,dict(provider='codex',source='verified_adapter',code='quota_exhausted',exit_code=1),{},execution_state='running')
        self.assertEqual(result['action'],'RECONCILE')
