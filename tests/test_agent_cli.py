import json
import subprocess
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / 'bin/max-agent'

class AgentCLI(unittest.TestCase):
    def test_plan(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'odoo'; p.mkdir(); (p/'release.py').write_text('version_info=(19,0)')
            r = subprocess.run([str(CLI),'plan','--source',d,'--tag','model','--risk','high','--size','L'],capture_output=True,text=True,check=True)
            result=json.loads(r.stdout)
            self.assertFalse(result['execution_authorized'])
            self.assertFalse(result['version_verified'])
            self.assertIn('max-security-review',result['skills'])
    def test_invalid_source(self):
        with tempfile.TemporaryDirectory() as d:
            r=subprocess.run([str(CLI),'plan','--source',d,'--tag','model','--risk','high','--size','L'],capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0)
            self.assertEqual(r.stdout,'')
    def test_no_launch(self):
        r=subprocess.run([str(CLI),'execute'],capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0)
