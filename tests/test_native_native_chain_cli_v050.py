import unittest,tempfile,io,json,contextlib
from pathlib import Path
from unittest.mock import patch
from native_native_chain_cli_v050 import main,native_invoke
class Test(unittest.TestCase):
 def test_plan(self):
    b=io.StringIO()
    with contextlib.redirect_stdout(b): main(['plan','fixture'])
    self.assertEqual(len(json.loads(b.getvalue())['scopes']),3)
 def test_duplicate(self):
    with self.assertRaises(SystemExit): main(['plan','fixture','--providers','codex','codex'])
 def test_native(self):
    with tempfile.TemporaryDirectory() as d, patch('native_native_chain_cli_v050.runner.execute',return_value=('record','answer')) as r:
        j=Path(d); gate=lambda:None
        self.assertEqual(native_invoke({}, {'provider':'codex'},'prompt',j,gate),('record','answer')); r.assert_called_once_with('codex',{},'prompt',j/'workspace',j,gate)
 def test_unknown(self):
    with tempfile.TemporaryDirectory() as d, patch('native_native_chain_cli_v050.runner.execute',side_effect=RuntimeError('quota')):
        with self.assertRaisesRegex(RuntimeError,'quota'): native_invoke({}, {'provider':'codex'},'prompt',Path(d),lambda:None)
