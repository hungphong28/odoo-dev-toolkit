import unittest, tempfile, pathlib, json, hashlib
from unittest.mock import patch, Mock
from native_runtime_cli_v050 import main
from native_runtime_reconcile_v050 import inspect
from native_controller_v050 import plan
from native_approval_v050 import fingerprint
class Test(unittest.TestCase):
 def test_route(self):
  with patch('native_native_chain_cli_v050.main') as m:
   main(['resume','fixture','--providers','antigravity','codex']); m.assert_called_once_with(['resume','fixture','--providers','antigravity','codex'])
 def test_duplicate(self):
  with self.assertRaises(SystemExit): main(['plan','fixture','--providers','codex','codex'])
 def scenario(self,drift=False,active=False):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d); scope,_=plan('fixture','antigravity'); a=fingerprint(scope); job=root/('job-'+a); job.mkdir(); proof=job/'preflight-unavailable.json'; proof.write_text(json.dumps(dict(scope=a,cleanup_verified=True,model_released=False,reason='CONFIRMED_QUOTA'))); store=Mock(); store.status.return_value=dict(state='ABORTED_PRE_RELEASE',evidence_sha256=hashlib.sha256(proof.read_bytes()).hexdigest()); journal=Mock(); journal.status.return_value=[dict(id=a,provider='antigravity',state='FINISHED',result='PRE_RELEASE_QUOTA')]
   if drift: proof.write_text('{}')
   if active:
    scope,_=plan('fixture','codex'); journal.status.return_value.append(dict(id=fingerprint(scope),provider='codex',state='STARTED',result=None))
   return inspect(journal,store,'fixture',root)['action']
 def test_exhausted(self): self.assertEqual(self.scenario(),'WAIT_PROVIDER_AVAILABLE')
 def test_drift(self): self.assertEqual(self.scenario(drift=True),'STOP_EVIDENCE_DRIFT')
 def test_active(self): self.assertEqual(self.scenario(active=True),'RECONCILE_SIDE_EFFECTS')
