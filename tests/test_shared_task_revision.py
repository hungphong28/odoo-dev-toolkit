import tempfile
import unittest
from pathlib import Path
from task_continuity import TaskStore, hash_value

class SharedTaskRevisionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = TaskStore(self.root / 'state')
        self.store.initialize('demo', 'task', hash_value('base'), hash_value('scope'), 'claude')
        self.evidence = self.root / 'evidence'
        self.evidence.write_text('operator reconciliation fixture')

    def test_stale_handoff_rejected(self):
        self.store.checkpoint('source', self.evidence, 0)
        with self.assertRaisesRegex(RuntimeError, 'STALE_TASK_REVISION'):
            self.store.handoff('gemini', 'confirmed_quota', expected_revision=0)
        self.assertEqual(self.store.read()['provider'], 'claude')

    def test_current_handoff_preserves_checkpoint(self):
        self.store.checkpoint('source', self.evidence, 0)
        result = self.store.handoff('gemini', 'confirmed_quota', expected_revision=1)
        self.assertEqual(result['revision'], 2)
        self.assertFalse(result['execution_authorized'])
        self.assertEqual(len(self.store.read()['checkpoints']), 1)

    def test_tampered_reconciliation_blocks_new_job(self):
        self.store.job_start('first', 0)
        self.store.job_reconcile('first', self.evidence, 1)
        self.evidence.write_text('changed')
        with self.assertRaisesRegex(RuntimeError, 'JOB_RECONCILIATION_REQUIRED'):
            self.store.job_start('second', 2)

    def test_valid_reconciliation_allows_new_job(self):
        self.store.job_start('first', 0)
        self.store.job_reconcile('first', self.evidence, 1)
        self.assertEqual(self.store.job_start('second', 2)['state'], 'STARTED')

    def test_tampered_checkpoint_blocks_handoff(self):
        self.store.checkpoint('source', self.evidence, 0)
        self.evidence.write_text('changed')
        with self.assertRaisesRegex(RuntimeError, 'CHECKPOINT_INTEGRITY_REQUIRED'):
            self.store.handoff('gemini', 'confirmed_quota', expected_revision=1)
        self.assertEqual(self.store.read()['provider'], 'claude')
        self.assertEqual(self.store.read()['revision'], 1)
