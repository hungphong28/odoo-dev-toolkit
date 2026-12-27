import tempfile,unittest
from pathlib import Path
from native_dispatch_v050 import dispatch,scope_for,fingerprint
from native_approval_v050 import ApprovalStore
class Ledger:
    def ingest(self,r): self.record=r
class Test(unittest.TestCase):
    def test_release(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); s=ApprovalStore(p/'db'); j=p/'job'; j.mkdir(); scope,prompt=scope_for('codex'); l=Ledger()
            def invoke(release):
                release(); return {'provider':'codex'},'wrong'
            try:
                self.assertEqual(dispatch(s,l,scope,prompt,fingerprint(scope),j,invoke),'FAILED')
                self.assertEqual(l.record['business_status'],'FAILED')
                self.assertEqual(s.status(fingerprint(scope))['state'],'FINISHED')
                with self.assertRaises(Exception): dispatch(s,l,scope,prompt,fingerprint(scope),j,invoke)
            finally: s.close()
    def test_denied(self):
        scope,prompt=scope_for('claude')
        with self.assertRaises(ValueError): dispatch(None,None,scope,prompt,'bad',None,None)
    def test_uncertain(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); s=ApprovalStore(p/'db'); j=p/'job'; j.mkdir(); scope,prompt=scope_for('antigravity')
            def invoke(release): release(); raise RuntimeError('interrupted')
            try:
                with self.assertRaises(RuntimeError): dispatch(s,None,scope,prompt,fingerprint(scope),j,invoke)
                self.assertTrue(s.status(fingerprint(scope))['reconcile_required'])
            finally: s.close()
