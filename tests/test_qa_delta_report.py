import unittest
from qa_governance import REQUIRED,COUNTS,AUTHORITY
from qa_delta_report import build

class QA(unittest.TestCase):

    def setUp(self):
        self.a={k:False for k in AUTHORITY}
        self.a["gates"]={k:"PASS" for k in REQUIRED}

        self.a["gates"].update(
            zip(COUNTS,(1,2,15))
        )

        self.r={
            "status":"PASS",
            "missing":[],
            "expected":1,
            "results":[{
                "file":"test_x.py",
                "status":"PASS",
                "returncode":0,
                "tests":2,
                "log_sha256":"a"*64
            }]
        }

    def report(self,b="PASS",n=5):
        return build(self.a,self.r,n,b,"b"*64)

    def test_no_authority(self):
        r=self.report()
        self.assertFalse(r["release_authorized"])
        self.assertEqual(
            r["blockers"],
            {"candidate_full_regression":"PENDING"}
        )

    def test_browser_block(self):
        self.assertEqual(
            self.report("BLOCKED")["blockers"]["browser_synthetic"],
            "BLOCKED"
        )

    def test_count(self):
        self.r["results"][0]["tests"]=3
        with self.assertRaises(ValueError):
            self.report()

    def test_failed_row(self):
        self.r["results"][0]["returncode"]=1
        with self.assertRaises(ValueError):
            self.report()

    def test_missing(self):
        self.r["missing"]=["test_security.py"]
        with self.assertRaises(ValueError):
            self.report()

    def test_delta(self):
        with self.assertRaises(ValueError):
            self.report(n=True)

    def test_provider_block(self):
        self.a["gates"]["antigravity_controlled_synthetic"]="BLOCKED"
        self.assertEqual(
            self.report()["blockers"]["antigravity_controlled_synthetic"],
            "BLOCKED"
        )

if __name__=="__main__":
    unittest.main()
