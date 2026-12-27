import unittest, tempfile, subprocess, json
from pathlib import Path
from unittest.mock import patch
from native_runner_v050 import quota_patch, ConfirmedQuota
from native_native_chain_cli_v050 import native_invoke
from native_provider_chain_v050 import PreflightUnavailable
class Test(unittest.TestCase):
 def test_anchor(self):
    with self.assertRaises(RuntimeError): quota_patch('unknown')
 def test_adapter(self):
    from native_controller_v050 import plan
    with tempfile.TemporaryDirectory() as d, patch('native_native_chain_cli_v050.runner.execute',side_effect=ConfirmedQuota()):
        s,p=plan('fixture','antigravity'); j=Path(d)
        with self.assertRaises(PreflightUnavailable): native_invoke({},s,p,j,lambda: self.fail('release'))
        self.assertEqual(json.loads((j/'preflight-unavailable.json').read_text())['reason'],'CONFIRMED_QUOTA')
