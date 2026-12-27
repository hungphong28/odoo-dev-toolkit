import tempfile
import unittest
from pathlib import Path
from context_optimizer import encoded, summarize_log
from output_evidence import record, search

class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/'logs').mkdir(mode=0o700)
        self.scope=(self.root,'demo','task','a'*40)
        self.log=self.root/'logs'/'qa.log'
    def write(self,text):
        self.log.write_text(text)
        self.log.chmod(0o600)
    def test_pass_search_and_bound(self):
        self.write('PASS ordinary result\n'*1000+'Ran 42 tests in 1s\n')
        result=record(*self.scope,'qa.log',0,'python',1024)
        self.assertEqual(result['counts']['reported_tests'],42)
        self.assertLess(len(encoded(result)),1024)
        self.assertEqual(result['visible_bytes'],len(encoded(result)))
        self.assertNotIn('diagnostics',result)
        rows=search(*self.scope,'ordinary result',1024,2)
        self.assertEqual(len(rows['records']),2)
        self.assertTrue(rows['truncated'])
        self.assertEqual(record(*self.scope,'qa.log',0,'python'),result)
    def test_error_and_redaction(self):
        self.write('PASS repeated\n'*1000+'password=secret-value\n-----BEGIN PRIVATE KEY-----\nsecret-pem\n-----END PRIVATE KEY-----\nRuntimeError: failure last\n')
        before=self.log.read_bytes()
        result=record(*self.scope,'qa.log',1)
        self.assertIn('failure last',str(result))
        self.assertFalse(search(*self.scope,'secret-value')['records'])
        self.assertFalse(search(*self.scope,'secret-pem')['records'])
        self.assertEqual(before,self.log.read_bytes())
        self.assertIn('failure last',str(summarize_log(self.log,1,1024)))
    def test_wrong_scope(self):
        self.write('log')
        record(*self.scope,'qa.log',0)
        with self.assertRaises(ValueError): search(self.root,'other','task','a'*40,'log')
    def test_duplicate_drift(self):
        self.write('one')
        record(*self.scope,'qa.log',0)
        self.write('two')
        with self.assertRaises(ValueError): record(*self.scope,'qa.log',0)
    def test_symlink_and_permissions(self):
        self.write('a')
        self.log.chmod(0o644)
        with self.assertRaises(ValueError): record(*self.scope,'qa.log',0)
        self.log.rename(self.log.with_suffix('.bak'))
        self.log.symlink_to(self.log.with_suffix('.bak'))
        with self.assertRaises(ValueError): record(*self.scope,'qa.log',0)
    def test_bounds(self):
        self.write('ERROR '+('ế'*1000)+'\n')
        r=record(*self.scope,'qa.log',1,'generic',1024)
        self.assertLessEqual(len(encoded(r)),1024)
        self.assertLessEqual(len(encoded(search(*self.scope,'ERROR',1024))),1024)
    def test_invalid_exit(self):
        self.write('PASS')
        with self.assertRaises(ValueError): record(*self.scope,'qa.log',True)
