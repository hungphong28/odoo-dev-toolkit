"""Exercise checkpoint reuse and invalidation without running the full suite."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import run_release_tests as runner


class ReleaseRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'source'
        self.tests = self.root / 'tests'
        self.tests.mkdir(parents=True)
        self.report = Path(self.temp.name) / 'report.json'
        self.test = self.tests / 'test_secure_context_bundle.py'
        self.test.write_text('import unittest\nclass Example(unittest.TestCase):\n def test_ok(self): self.assertTrue(True)\n')

    def run_suite(self):
        with patch.object(runner, 'ROOT', self.root), contextlib.redirect_stdout(io.StringIO()):
            rc = runner.run(SimpleNamespace(resume=True, timeout=10), self.report)
        return rc, json.loads(self.report.read_text())

    def test_reuse(self):
        self.assertEqual(self.run_suite()[0], 0)
        rc, data = self.run_suite()
        self.assertEqual(rc, 0)
        self.assertTrue(data['results'][0]['reused'])

    def test_interrupted_resume_preserves_unvisited_pass(self):
        other = self.tests / 'test_z.py'
        other.write_text(self.test.read_text())
        self.assertEqual(self.run_suite()[0], 0)
        original = runner.atomic
        def interrupt(path, data):
            original(path, data)
            if path == self.report and json.loads(data)['status'] == 'RUNNING':
                raise KeyboardInterrupt
        with patch.object(runner, 'atomic', interrupt):
            with self.assertRaises(KeyboardInterrupt): self.run_suite()
        rc, data = self.run_suite()
        self.assertEqual(rc, 0)
        self.assertEqual([r['reused'] for r in data['results']], [True, True])

    def test_source_change_invalidates(self):
        self.run_suite()
        self.test.write_text(self.test.read_text() + '\n# changed\n')
        rc, data = self.run_suite()
        self.assertEqual(rc, 0)
        self.assertFalse(data['results'][0]['reused'])

    def test_log_change_invalidates(self):
        self.run_suite()
        log = self.report.parent / (self.report.name + '.logs') / (self.test.name + '.log')
        log.write_text('tampered')
        rc, data = self.run_suite()
        self.assertEqual(rc, 0)
        self.assertFalse(data['results'][0]['reused'])

    def test_missing_security_blocks(self):
        self.test.rename(self.tests / 'test_other.py')
        rc, data = self.run_suite()
        self.assertEqual(rc, 1)
        self.assertEqual(data['status'], 'BLOCKED')
        self.assertIn(self.test.name, data['missing'])

    def test_missing_live_evidence_blocks_before_execution(self):
        (self.tests / 'test_native_execution_v050.py').write_text(self.test.read_text())
        with patch.dict('os.environ', {'MAX_LIVE_EVIDENCE': ''}):
            rc, data = self.run_suite()
        self.assertEqual(rc, 1)
        self.assertEqual(data['results'], [])
        self.assertIn('MAX_LIVE_EVIDENCE', data['dependency_blockers'])

    def test_evidence_change_invalidates_reuse(self):
        (self.tests / 'test_native_execution_v050.py').write_text(self.test.read_text())
        evidence = self.root.parent / 'evidence'
        evidence.mkdir()
        (evidence / 'execution-summary.json').write_text('{}')
        events = evidence / 'events.jsonl'
        events.write_text('{}\n')
        with patch.dict('os.environ', {'MAX_LIVE_EVIDENCE': str(evidence)}):
            self.assertEqual(self.run_suite()[0], 0)
            self.assertTrue(all(r['reused'] for r in self.run_suite()[1]['results']))
            events.write_text('{"changed":true}\n')
            rc, data = self.run_suite()
            self.assertEqual(rc, 0)
            self.assertFalse(any(r['reused'] for r in data['results']))

    def test_failure_blocks(self):
        self.test.write_text(self.test.read_text().replace('assertTrue(True)', 'assertTrue(False)'))
        rc, data = self.run_suite()
        self.assertEqual(rc, 1)
        self.assertEqual(data['results'][0]['status'], 'FAIL')

if __name__ == '__main__':
    unittest.main()
