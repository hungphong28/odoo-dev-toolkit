import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from qa_governance import digest
from qa_release_store import Store

class QA(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name)
        self.store=Store(self.root)
        self.src=self.root/'fixture';self.src.mkdir()
    def stage(self,content):
        (self.src/'hello').write_text(content)
        return self.store.stage(self.src,{'hello':digest(content.encode())})
    def test_roundtrip(self):
        a=self.stage('a');b=self.stage('b')
        self.store.switch(a);self.store.switch(b)
        self.assertEqual(self.store.rollback()['current'],a)
        self.assertEqual(self.store.switch(b)['current'],b)
    def test_stage_does_not_activate(self):
        self.stage('a');self.assertIsNone(self.store.status()['current'])
    def test_replay(self):
        a=self.stage('a');self.assertEqual(a,self.stage('a'))
        self.store.switch(a);self.assertIsNone(self.store.switch(a)['previous'])
    def test_no_previous(self):
        with self.assertRaises(ValueError):self.store.rollback()
    def test_bad_source(self):
        self.stage('a')
        with self.assertRaises(ValueError):self.store.stage(self.src,{'hello':'0'*64})
    def test_tampered_release(self):
        a=self.stage('a');self.store.switch(a)
        (self.store.releases/a/'source/hello').write_text('x')
        with self.assertRaises(ValueError):self.store.status()
    def test_pointer_failure(self):
        a=self.stage('a');b=self.stage('b');self.store.switch(a)
        with patch('qa_release_store.atomic',side_effect=OSError('interrupted')):
            with self.assertRaises(OSError):self.store.switch(b)
        self.assertEqual(self.store.status()['current'],a)
    def test_invalid_identifier(self):
        with self.assertRaises(ValueError):self.store.switch('../escape')
    def test_lock(self):
        with self.store.locked():
            with self.assertRaises(BlockingIOError):self.store.status()
    def test_symlink(self):
        (self.src/'hello').symlink_to('/dev/null')
        with self.assertRaises(ValueError):self.store.stage(self.src,{'hello':digest(b'')})
    def test_public_directory(self):
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):Store(self.root)
        self.root.chmod(0o700)

if __name__=='__main__':unittest.main()
