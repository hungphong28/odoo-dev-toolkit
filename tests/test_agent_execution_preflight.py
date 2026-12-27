import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from agent_execution_contract import prepare
from agent_execution_preflight import inspect

class Preflight(unittest.TestCase):
    def setUp(self):
        self.d=tempfile.TemporaryDirectory(); self.addCleanup(self.d.cleanup)
        self.c=prepare('claude',self.d.name,1,'task','a'*64,[])
    def test_root_missing_tools(self):
        with patch('agent_execution_preflight.os.geteuid',return_value=0), patch('agent_execution_preflight.shutil.which',return_value=None):
            r=inspect(self.c)
        self.assertIn('ROOT_RUNTIME',r['host_blockers']); self.assertIn('SANDBOX_TOOL_NOT_FOUND',r['host_blockers']); self.assertIn('PROVIDER_NOT_FOUND',r['host_blockers'])
    def test_no_implicit_authority(self):
        with patch('agent_execution_preflight.os.geteuid',return_value=1000), patch('agent_execution_preflight.shutil.which',return_value='/usr/bin/tool'), patch('agent_execution_preflight.os.access',return_value=False):
            r=inspect(self.c)
        self.assertEqual(r['status'],'WAIT_SANDBOX_AND_APPROVAL'); self.assertFalse(r['execution_authorized']); self.assertFalse(r['sandbox_verified'])
    def test_tamper(self):
        self.c['request']['revision']=2
        with self.assertRaisesRegex(ValueError,'INVALID_CONTRACT'): inspect(self.c)
    def test_docker(self):
        with patch('agent_execution_preflight.os.path.exists',return_value=True), patch('agent_execution_preflight.os.access',return_value=True):
            self.assertIn('DOCKER_SOCKET_ACCESS',inspect(self.c)['host_blockers'])
