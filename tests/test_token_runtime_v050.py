import unittest,tempfile,sqlite3,json
from pathlib import Path
from unittest.mock import patch
from token_runtime_v050 import preflight,historical,ledger_records
class Test(unittest.TestCase):
    def test_providers(self):
        for p in ('codex','claude','antigravity'):
            r=preflight(p); self.assertFalse(r['execution_authorized']); self.assertEqual(r['local_delta_added_pages'],0)
    def test_prompt_drift(self):
        with patch('token_runtime_v050.plan_for',return_value=({'prompt_sha256':'0'*64},'bad')):
            with self.assertRaises(ValueError): preflight('codex')
    def test_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ledger'; db=sqlite3.connect(p); db.execute('create table executions(payload text)'); r=dict(provider='codex',execution_id='a'*64,execution_kind='LIVE',status='SUCCEEDED',usage=dict(input_tokens=10,output_tokens=2)); db.execute('insert into executions values (?)',(json.dumps(r),)); db.commit(); db.close()
            self.assertEqual(historical([p,p],1)['executions'],1)
            with self.assertRaises(ValueError): historical([p],2)
    def test_missing_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): ledger_records(Path(d)/'missing')
