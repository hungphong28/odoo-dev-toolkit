import unittest,tempfile,hashlib
from pathlib import Path
from unittest.mock import patch
from native_authority_v050 import Authority
class Test(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.a=Authority(Path(self.t.name)/'db'); self.addCleanup(self.a.close)
        self.s=dict(task='fixture',provider='codex',bundle_sha256=hashlib.sha256(b'hello').hexdigest(),runner_sha256='a'*64,mode='INLINE_READ_ONLY')
    def issue(self):
        with patch('native_authority_v050.os.getuid',return_value=0): return self.a.issue(self.s,'APPROVE NATIVE MODEL')
    def test_denied(self):
        with self.assertRaises(PermissionError): self.a.claim('a'*64,self.s)
    def test_scope(self):
        k=self.issue()
        with self.assertRaises(PermissionError): self.a.claim(k,dict(self.s,provider='claude'))
        self.a.claim(k,self.s)
    def test_reuse(self):
        k=self.issue(); self.a.claim(k,self.s)
        with self.assertRaises(PermissionError): self.a.claim(k,self.s)
    def test_expired(self):
        k=self.issue()
        with patch('native_authority_v050.time.time',return_value=99999999999):
            with self.assertRaises(PermissionError): self.a.claim(k,self.s)
    def test_dispatch(self):
        k=self.issue()
        with patch('native_authority_v050.dispatch',return_value='PASSED') as d:
            self.assertEqual(self.a.execute(k,self.s,'hello',None,None,None,None),'PASSED'); d.assert_called_once()
    def test_drift(self):
        k=self.issue()
        with self.assertRaises(ValueError): self.a.execute(k,self.s,'wrong',None,None,None,None)
        self.a.claim(k,self.s)
