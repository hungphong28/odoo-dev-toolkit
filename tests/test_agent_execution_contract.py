import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
from agent_execution_contract import prepare

class Contract(unittest.TestCase):
    def test_binding(self):
        with tempfile.TemporaryDirectory() as d:
            a=prepare('claude',d,1,'task','a'*64,['max-odoo-source'])
            b=prepare('gemini',d,1,'task','a'*64,['max-odoo-source'])
            self.assertNotEqual(a['request_sha256'],b['request_sha256'])
            self.assertFalse(a['execution_authorized'])
    def test_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            for provider, revision, sha in [('codex',1,'a'*64),('claude',True,'a'*64),('claude',1,'bad')]:
                with self.assertRaises(ValueError): prepare(provider,d,revision,'task',sha,[])
    def test_root(self):
        with self.assertRaises(ValueError): prepare('claude','/',1,'task','a'*64,[])
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'link'; p.symlink_to(d)
            with self.assertRaises(ValueError): prepare('claude',str(p),1,'task','a'*64,[])
