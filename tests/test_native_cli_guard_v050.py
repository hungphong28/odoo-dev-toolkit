import unittest, subprocess, sys
from pathlib import Path
import native_dispatch_v050 as d
class Test(unittest.TestCase):
    def test_plan(self):
        import json
        r=subprocess.run([sys.executable,d.__file__,'codex'],capture_output=True,text=True,check=True)
        self.assertIs(json.loads(r.stdout)['execution_authorized'],False)
    def test_fingerprint_denied(self):
        for p in ('codex','claude','antigravity'):
            scope,_=d.scope_for(p)
            r=subprocess.run([sys.executable,d.__file__,p,'--approve',d.fingerprint(scope)],capture_output=True,text=True)
            self.assertNotEqual(r.returncode,0)
            self.assertIn('Live CLI disabled',r.stderr)
