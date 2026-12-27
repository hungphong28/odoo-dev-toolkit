import unittest,io,json,contextlib
from native_runtime_cli_v050 import main,decision
class Test(unittest.TestCase):
 def test_plan(self):
    b=io.StringIO()
    with contextlib.redirect_stdout(b): main(['plan','fixture'])
    d=json.loads(b.getvalue()); self.assertEqual(len(d['scopes']),3); self.assertFalse(d['execution_authorized'])
 def test_empty(self): self.assertEqual(decision([],{}),'WAIT_EXPLICIT_APPROVAL')
 def test_uncertain(self): self.assertEqual(decision([{}],{'action':'RECONCILE_SIDE_EFFECTS'}),'RECONCILE_SIDE_EFFECTS')
 def test_pass(self): self.assertEqual(decision([{}],{'action':'CONTINUE_NEXT_GATE'}),'CONTINUE_NEXT_GATE')
 def test_multiple(self): self.assertEqual(decision([{},{}],{}),'STOP_UNSUPPORTED_HISTORY')
