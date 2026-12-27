import unittest,tempfile
from pathlib import Path
from project_live_v050 import plan_for,execute
from native_authority_v050 import Authority
from native_approval_v050 import ApprovalStore
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
class Test(unittest.TestCase):
 def test_live_contract(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d); a=Authority(p/'a'); s=ApprovalStore(p/'s'); j=Orchestrator(p/'j'); l=ExecutionLedger(p/'l')
   try:
    scope,prompt=plan_for('codex')
    with self.assertRaises(PermissionError): a.issue(scope,'APPROVE PROJECT FIXTURE')
    key=a.issue(scope,'APPROVE PROJECT SYNTHETIC LIVE')
    def invoke(release):
     release(); return dict(provider='codex',execution_kind='LIVE',status='SUCCEEDED',workspace_kind='SYNTHETIC',workspace_write=False,api_key_mode=False,execution_id='fixture',session_id='fixture'), 'MAX_PROJECT_RESULT 42'
    with self.assertRaises(ValueError): execute(a,s,j,l,key,scope,prompt+'x',p,invoke)
    self.assertTrue(execute(a,s,j,l,key,scope,prompt,p,invoke)['synthetic_acceptance'])
    with self.assertRaises(PermissionError): execute(a,s,j,l,key,scope,prompt,p,invoke)
   finally:
    for x in (a,s,j,l): x.close()
