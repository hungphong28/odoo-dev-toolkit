import pathlib
import subprocess
import sys
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
START="===== COPY OUTPUT TỪ ĐÂY ====="
END="===== HẾT OUTPUT ====="

class TerminalMarkers(unittest.TestCase):
    def runner(self,*args):
        return subprocess.run([sys.executable,"-B",str(ROOT/"tests/run_release_tests.py"),*args],capture_output=True,text=True)
    def test_help_markers(self):
        r=self.runner("--help")
        self.assertEqual(r.returncode,0)
        self.assertTrue(r.stdout.startswith(START+"\n"))
        self.assertTrue(r.stdout.endswith(END+"\n"))
    def test_failure_markers(self):
        r=self.runner()
        self.assertNotEqual(r.returncode,0)
        self.assertEqual(r.stdout.splitlines(),[START,END])
    def test_machine_mode(self):
        r=self.runner("--no-markers","--help")
        self.assertEqual(r.returncode,0)
        self.assertNotIn(START,r.stdout)
        self.assertNotIn(END,r.stdout)
    def test_shell_wrapper_status(self):
        for code in (0,7):
            r=subprocess.run(["bash","-c",'source "$1"; max_copy_run bash -c "echo synthetic; exit $2"',"test",str(ROOT/"lib/terminal_output.sh"),str(code)],capture_output=True,text=True)
            self.assertEqual(r.returncode,code)
            self.assertEqual(r.stdout.splitlines(),[START,"synthetic",END])
