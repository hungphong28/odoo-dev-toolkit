import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from project_live_cli_v050 import lifecycle, checked_context, CONFIRM
from project_live_v050 import plan_for
class Test(unittest.TestCase):
    def test_parity(self):
        for p in ('codex','claude','antigravity'):
            s,t=plan_for(p)
            self.assertFalse(checked_context(p,s,t)['execution_authorized'])
    def test_drift(self):
        s,t=plan_for('codex')
        with self.assertRaises(ValueError): checked_context('codex',s,t+'x')
    def test_block_before_plan(self):
        with tempfile.TemporaryDirectory() as d, patch('project_live_cli_v050.preflight',side_effect=ValueError('blocked')):
            with self.assertRaises(ValueError): lifecycle(d,'plan','codex')
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_block_before_grant_and_run(self):
        with tempfile.TemporaryDirectory() as d:
            lifecycle(d,'plan','codex')
            with patch('project_live_cli_v050.preflight',side_effect=ValueError('blocked')), patch('project_live_cli_v050.runner.execute') as invoke:
                for a in ('approve','run'):
                    with self.assertRaises(ValueError): lifecycle(d,a,'codex',CONFIRM)
                invoke.assert_not_called()
            self.assertFalse((Path(d)/'authority.sqlite').exists())
