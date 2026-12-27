import tempfile,unittest
from pathlib import Path
from qa_governance import digest
from versioned_install import install,activate

class Test(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.prefix=self.root/'prefix';self.prefix.mkdir()
        self.src=self.root/'source';self.src.mkdir()
        (self.src/'bin').mkdir()
    def stage(self,data):
        (self.src/'bin/tool').write_bytes(data)
        return install(self.prefix,self.src,{'bin/tool':digest(data)})
    def test_install_and_switch(self):
        a=self.stage(b'a');b=self.stage(b'b')
        self.assertFalse((self.prefix/'current').exists())
        self.assertEqual((activate(self.prefix,a)/'bin/tool').read_bytes(),b'a')
        self.assertEqual((activate(self.prefix,b)/'bin/tool').read_bytes(),b'b')
        self.assertEqual((activate(self.prefix,a)/'bin/tool').read_bytes(),b'a')
    def test_executable(self):
        a=self.stage(b'a')
        self.assertEqual((activate(self.prefix,a)/'bin/tool').stat().st_mode&0o777,0o755)
    def test_replay(self):
        self.assertEqual(self.stage(b'a'),self.stage(b'a'))
    def test_bad_manifest(self):
        self.stage(b'a')
        with self.assertRaises(ValueError):
            install(self.prefix,self.src,{'bin/tool':'0'*64})
    def test_invalid_id(self):
        with self.assertRaises(ValueError):activate(self.prefix,'../x')
    def test_tamper(self):
        a=self.stage(b'a')
        p=activate(self.prefix,a)/'bin/tool';p.write_bytes(b'b')
        with self.assertRaises(ValueError):activate(self.prefix,a)
    def test_mode_tamper(self):
        a=self.stage(b'a')
        p=activate(self.prefix,a)/'bin/tool';p.chmod(0o777)
        with self.assertRaises(ValueError):activate(self.prefix,a)
    def test_pointer_symlink_escape(self):
        a=self.stage(b'a');(self.prefix/'current').symlink_to(self.src)
        with self.assertRaises(ValueError):activate(self.prefix,a)
    def test_writable_prefix(self):
        self.prefix.chmod(0o777)
        try:
            with self.assertRaises(ValueError):self.stage(b'a')
        finally:self.prefix.chmod(0o755)
if __name__=='__main__':unittest.main()
