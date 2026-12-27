import unittest
from test_agent_handoff import HandoffTest
from agent_recovery import recovery_manifest
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixture=HandoffTest(); self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
    def test_manifest(self):
        f=self.fixture; f.run_route(statuses={}); m=recovery_manifest(f.store,f.store.read()['revision']); self.assertFalse(m['source_included']); self.assertFalse(m['external_transfer_authorized']); self.assertEqual(m['context'],f.context)
    def test_missing(self):
        with self.assertRaises(ValueError): recovery_manifest(self.fixture.store,0)
    def test_tamper(self):
        f=self.fixture; f.run_route(statuses={}); from pathlib import Path
        Path(f.store.read()['checkpoints'][-1]['evidence']).write_text('{}')
        with self.assertRaises(ValueError): recovery_manifest(f.store,f.store.read()['revision'])
