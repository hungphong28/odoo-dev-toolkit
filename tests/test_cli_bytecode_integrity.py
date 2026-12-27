import os
import sys
import subprocess
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def bytecode():
    return sorted(
        str(p.relative_to(ROOT))
        for p in ROOT.rglob("*.pyc")
    )

class CLIBytecodeIntegrity(unittest.TestCase):

    def execute(self,argv):
        env=dict(os.environ)
        env.pop("PYTHONDONTWRITEBYTECODE",None)
        env.pop("PYTHONPATH",None)

        before=bytecode()

        proc=subprocess.run(
            argv,cwd=ROOT,env=env,
            capture_output=True,text=True,timeout=30
        )

        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertEqual(bytecode(),before)

    def test_python_launchers(self):
        for p in sorted((ROOT/"bin").iterdir()):
            if "python3" in p.read_text().splitlines()[0]:
                with self.subTest(command=p.name):
                    self.execute([str(p),"--help"])
                    self.execute([sys.executable,str(p),"--help"])

    def test_shell_python_delegation(self):
        self.execute([
            str(ROOT/"bin/max-project-context"),
            "discover","--help"
        ])

if __name__=="__main__":
    unittest.main()
