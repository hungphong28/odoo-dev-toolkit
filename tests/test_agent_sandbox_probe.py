import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import agent_sandbox_probe as p

class ProbeTests(unittest.TestCase):
    @patch.object(p.os,'geteuid',return_value=0)
    def test_root(self,_):
        self.assertEqual(p.probe()['reason'],'ROOT_RUNTIME')
    @patch.object(p.os,'geteuid',return_value=1000)
    @patch.object(p.shutil,'which',return_value=None)
    def test_missing(self,*_):
        self.assertEqual(p.probe()['reason'],'SANDBOX_TOOL_NOT_FOUND')
    @patch.object(p.os,'geteuid',return_value=1000)
    @patch.object(p.shutil,'which',return_value='/usr/bin/bwrap')
    @patch.object(p.subprocess,'run',return_value=subprocess.CompletedProcess([],0))
    def test_success_not_authorization(self,run,*_):
        result=p.probe(); self.assertEqual(result['status'],'PROBE_PASS'); self.assertFalse(result['execution_authorized'])
        self.assertIn('--unshare-all',run.call_args.args[0]); self.assertNotIn('--share-net',run.call_args.args[0])
    @patch.object(p.os,'geteuid',return_value=1000)
    @patch.object(p.shutil,'which',return_value='/usr/bin/bwrap')
    @patch.object(p.subprocess,'run',side_effect=subprocess.TimeoutExpired([],15))
    def test_timeout(self,*_):
        self.assertEqual(p.probe()['status'],'BLOCKED')
if __name__=='__main__': unittest.main()
