import json,tempfile,unittest,subprocess
from pathlib import Path
from p07_container_guard import observe
class Guard(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p=Path(self.tmp.name); self.cid='a'*64; (self.p/'container-id.txt').write_text(self.cid)
 def mock(self,state,cid=None):
    return lambda *a,**k: subprocess.CompletedProcess(a,0,json.dumps([{'Id':cid or self.cid,'State':state}]),'')
 def test_active(self): self.assertEqual(observe(self.p,self.mock({'Running':True})),'ACTIVE')
 def test_terminal(self): self.assertEqual(observe(self.p,self.mock({'Running':False,'Status':'exited'})),'TERMINAL_OBSERVED')
 def test_wrong_id(self): self.assertEqual(observe(self.p,self.mock({'Running':True},'b'*64)),'UNKNOWN')
 def test_missing(self):
    (self.p/'container-id.txt').unlink(); self.assertEqual(observe(self.p),'UNKNOWN')
 def test_error(self):
    def fail(*a,**k): raise subprocess.CalledProcessError(1,a)
    self.assertEqual(observe(self.p,fail),'UNKNOWN')
