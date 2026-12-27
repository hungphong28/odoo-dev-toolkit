"""Independent replacement coverage; original excluded from source export."""
import copy
import unittest
from secure_context_bundle import prepare, verify, context_digest, digest

class SecureBundleTest(unittest.TestCase):
    def fixture(self):
        path='addons/demo/models.py'
        h='a'*64
        pages=[{'records':[{'path':path,'sha256':h,'source':'class Demo: pass','start_line':1,'end_line':1}]}]
        return dict(snapshot_verified=True,indexed_query_complete=True,external_transfer_authorized=False,commit='b'*40,graph_sha256='c'*64,source_hashes={path:h},context_sha256=context_digest(pages),context=dict(complete=True,source_verified=True,index_exhausted=True,external_transfer_authorized=False,pages=pages))
    def build(self,s):
        s['context_sha256']=context_digest(s['context']['pages'])
        return prepare(s,'demo','task',['addons/demo'])
    def test_roundtrip(self):
        b=self.build(self.fixture()); r=verify(b,'demo','task','b'*40,b['bundle_sha256']); self.assertTrue(r['bundle_verified']); self.assertFalse(r['execution_authorized'])
    def test_secret(self):
        s=self.fixture(); s['context']['pages'][0]['records'][0]['source']='password = '+repr('synthetic'+'-fixture')
        with self.assertRaisesRegex(ValueError,'SENSITIVE_CONTEXT'): self.build(s)
    def test_scope(self):
        s=self.fixture(); s['context']['pages'][0]['records'][0]['path']='other/model.py'
        with self.assertRaisesRegex(ValueError,'SOURCE_OUTSIDE'): self.build(s)
    def test_tamper(self):
        b=self.build(self.fixture()); h=b['bundle_sha256']; b['body']['task']='other'
        with self.assertRaisesRegex(ValueError,'FINGERPRINT'): verify(b,'demo','task','b'*40,h)
    def test_authority(self):
        b=self.build(self.fixture()); b['body']['execution_authorized']=True; b['bundle_sha256']=digest(b['body'])
        with self.assertRaisesRegex(ValueError,'AUTHORITY'): verify(b,'demo','task','b'*40,b['bundle_sha256'])
    def test_incomplete(self):
        s=self.fixture(); s['context']['complete']=False
        with self.assertRaisesRegex(ValueError,'INCOMPLETE'): self.build(s)
    def test_inventory(self):
        s=self.fixture(); s['source_hashes']['addons/demo/other.py']='d'*64
        with self.assertRaisesRegex(ValueError,'INVENTORY'): self.build(s)
