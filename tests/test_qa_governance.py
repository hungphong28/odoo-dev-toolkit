import tarfile
import pathlib
import tempfile
import unittest
from qa_governance import REQUIRED, COUNTS, AUTHORITY, digest, evaluate, verify_source, load, verify_evidence, verify_archive_metadata, EVIDENCE_KEYS

class GovernanceTests(unittest.TestCase):
    def setUp(self):
        self.a={k:False for k in AUTHORITY}
        self.a["gates"]={k:"PASS" for k in REQUIRED}
        self.a["gates"].update({k:1 for k in COUNTS})
    def test_all_pass_no_authority(self):
        r=evaluate(self.a)
        self.assertEqual(r["decision"],"WAIT_PM_APPROVAL")
        self.assertFalse(r["release_authorized"])
        self.assertFalse(r["execution_authorized"])
    def test_blocked(self):
        self.a["gates"]["antigravity_controlled_synthetic"]="BLOCKED"
        self.assertEqual(evaluate(self.a)["decision"],"BLOCKED")
    def test_pending(self):
        self.a["gates"]["live_project_runner"]="PENDING"
        self.assertEqual(evaluate(self.a)["decision"],"BLOCKED")
    def test_fail(self):
        self.a["gates"]["sandbox_offline"]="FAIL"
        self.assertEqual(evaluate(self.a)["decision"],"BLOCKED")
    def test_missing(self):
        del self.a["gates"]["live_project_runner"]
        with self.assertRaises(ValueError): evaluate(self.a)
    def test_unknown(self):
        self.a["gates"]["new_gate"]="PASS"
        with self.assertRaises(ValueError): evaluate(self.a)
    def test_forged_grant(self):
        self.a["release_authorized"]=True
        with self.assertRaises(ValueError): evaluate(self.a)
    def test_boolean_count(self):
        self.a["gates"]["regression_groups"]=True
        with self.assertRaises(ValueError): evaluate(self.a)
    def test_empty_pass(self):
        self.a["gates"]["regression_groups"]=0
        with self.assertRaises(ValueError): evaluate(self.a)
    def test_source(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); f=p/"a.py"; f.write_bytes(b"x=1")
            m={"a.py":digest(b"x=1")}
            self.assertEqual(verify_source(p,m),1)
            f.write_bytes(b"x=2")
            with self.assertRaises(ValueError): verify_source(p,m)
    def test_added_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)
            (p/"a").write_bytes(b"x")
            (p/"b").write_bytes(b"y")
            with self.assertRaises(ValueError): verify_source(p,{"a":digest(b"x")})
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); (p/"a").write_bytes(b"x")
            (p/"b").symlink_to("a")
            with self.assertRaises(ValueError): verify_source(p,{"a":digest(b"x")})
    def test_evidence_tamper_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); paths={}
            self.a["evidence"]={}
            for k in EVIDENCE_KEYS:
                f=p/k; f.write_bytes(k.encode())
                paths[k]=f
                self.a["evidence"][k]=digest(k.encode())
            self.assertEqual(verify_evidence(self.a,paths),6)
            paths[next(iter(paths))].write_bytes(b"tampered")
            with self.assertRaises(ValueError): verify_evidence(self.a,paths)
            paths.pop(next(iter(paths)))
            with self.assertRaises(ValueError): verify_evidence(self.a,paths)
    def test_archive_metadata_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)
            for name in ("acceptance.json","source-manifest.json"):
                (p/name).write_text("{}")
            with tarfile.open(p/"a.tar.gz","w:gz") as t:
                for name in ("acceptance.json","source-manifest.json"):
                    t.add(p/name,arcname=name)
            verify_archive_metadata(p,p/"a.tar.gz")
            (p/"acceptance.json").write_text('{"changed":true}')
            with self.assertRaises(ValueError): verify_archive_metadata(p,p/"a.tar.gz")
    def test_duplicate_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"a.json"
            p.write_text('{"status":"FAIL","status":"PASS"}')
            with self.assertRaises(ValueError): load(p)

if __name__=="__main__":
    unittest.main()
