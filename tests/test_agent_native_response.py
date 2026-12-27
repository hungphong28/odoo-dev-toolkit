import json, unittest
from agent_native_response import normalize, decision
from provider_engine import ProviderStatus

class Adapter(unittest.TestCase):
    def raw(self, provider="claude", **kwargs):
        d = (dict(type="result", subtype="success", is_error=False, result="OK")
             if provider=="claude" else dict(status="SUCCESS", response="OK"))
        d.update(kwargs)
        return json.dumps(d).encode()
    def test_claude(self):
        self.assertEqual(normalize("claude",self.raw(),0)["code"],"completed")
    def test_agy(self):
        self.assertEqual(normalize("antigravity",self.raw("antigravity"),0)["code"],"completed")
    def test_missing_exit(self):
        r=normalize("claude",self.raw(),None)
        self.assertTrue(r["native_success"])
        self.assertEqual(decision(r,{})["action"],"RECONCILE")
    def test_failure(self):
        self.assertEqual(normalize("claude",self.raw(),1)["code"],"unknown")
    def test_quota_text_not_authority(self):
        r=normalize("claude",self.raw(is_error=True,result="quota exhausted"),1)
        self.assertEqual(decision(r,{"antigravity":ProviderStatus(True,True,True,True,True)},effects_reconciled=True)["action"],"STOP")
    def test_bad_marker(self):
        self.assertFalse(normalize("claude",self.raw(),0,expected_marker="NOT_OK")["native_success"])
    def test_reconcile_first(self):
        self.assertEqual(decision(normalize("claude",self.raw(),0),{})["action"],"RECONCILE")
    def test_verify_not_accept(self):
        r=decision(normalize("claude",self.raw(),0),{},effects_reconciled=True)
        self.assertEqual(r["action"],"VERIFY")
        self.assertFalse(r["execution_authorized"])
    def test_duplicate(self):
        with self.assertRaises(ValueError): normalize("claude",b'{"type":"result","type":"x"}',0)
    def test_invalid_json(self):
        with self.assertRaises(ValueError): normalize("claude",b'not json',0)
    def test_nonfinite(self):
        with self.assertRaises(ValueError): normalize("claude",b'{"x":NaN}',0)
    def test_bool_exit(self):
        with self.assertRaises(ValueError): normalize("claude",self.raw(),False)
    def test_false_status(self):
        self.assertEqual(normalize("antigravity",self.raw("antigravity",status="FAILED"),0)["code"],"unknown")
    def test_unsupported(self):
        with self.assertRaises(ValueError): normalize("gemini",self.raw(),0)
    def test_oversize(self):
        with self.assertRaises(ValueError): normalize("claude",b"x"*(8*1024*1024+1),0)
if __name__=="__main__": unittest.main()
