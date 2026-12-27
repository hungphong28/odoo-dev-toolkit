import hashlib
import json
import unittest
import zipfile
from pathlib import Path
from agent_recovery_package import create
import test_agent_handoff

class PackageTest(unittest.TestCase):
    def setUp(self):
        self.f = test_agent_handoff.HandoffTest()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.run_route(statuses={})
        self.rev = self.f.store.read()['revision']
        self.path = self.f.root.parent / 'recovery.zip'

    def test_package(self):
        result = create(self.f.store, self.rev, self.path)
        self.assertEqual(result['sha256'], hashlib.sha256(self.path.read_bytes()).hexdigest())
        with zipfile.ZipFile(self.path) as z:
            self.assertEqual(set(z.namelist()), {'recovery.json','SHA256SUMS'})
            self.assertFalse(json.loads(z.read('recovery.json'))['source_included'])
            self.assertEqual(z.read('SHA256SUMS').decode().split()[0], hashlib.sha256(z.read('recovery.json')).hexdigest())
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_no_overwrite(self):
        self.path.write_bytes(b'old')
        with self.assertRaises(FileExistsError): create(self.f.store,self.rev,self.path)
        self.assertEqual(self.path.read_bytes(),b'old')

    def test_stale(self):
        with self.assertRaisesRegex(RuntimeError, '^STALE_TASK_REVISION$'): create(self.f.store,self.rev-1,self.path)
        self.assertFalse(self.path.exists())
