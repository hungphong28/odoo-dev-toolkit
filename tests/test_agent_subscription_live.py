import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import agent_subscription_live as live
import agent_subscription_transport as transport

class Test(unittest.TestCase):
    def test_result(self):
        raw=json.dumps(dict(status="SUCCESS",response="MAX_PROJECT_RESULT 42",
          conversation_id="fixture",num_turns=1,usage=dict(input_tokens=10,
          output_tokens=2,cache_read_tokens=3,total_tokens=12))).encode()
        rec,ans=transport.validate_result("antigravity",raw,0)
        self.assertEqual(rec["usage"]["total_tokens"],12)
        self.assertEqual(ans,"MAX_PROJECT_RESULT 42")
        for bad,rc in [(raw,1),(raw.replace(b"42",b"43"),0),(raw.replace(b'12',b'13'),0)]:
            with self.assertRaises(ValueError): transport.validate_result("antigravity",bad,rc)
    def test_fixed_scope(self):
        scope,prompt,b=live.binding()
        self.assertEqual(scope["provider"],"antigravity")
        self.assertEqual(len(b["endpoints"]),3)
        self.assertIn("MAX_PROJECT_RESULT 42",prompt)
        self.assertFalse("www.googleapis.com" not in b["endpoints"])
    def test_no_grant_and_no_replay(self):
        with tempfile.TemporaryDirectory() as d, patch.object(live.os,"geteuid",return_value=0), patch.object(live,"private",side_effect=lambda x:Path(x)), patch.object(live,"read",side_effect=lambda p:json.loads(p.read_text())), patch.object(live,"host") as host:
            live.lifecycle(d,"plan")
            with self.assertRaises(FileNotFoundError): live.lifecycle(d,"run")
            host.assert_not_called()
            job=Path(d)/live.PROVIDER
            live.put(job/"started.json",{})
            with self.assertRaisesRegex(ValueError,"JOB_ALREADY_STARTED"): live.lifecycle(d,"run")
            host.assert_not_called()
    def test_transport_drift(self):
        with tempfile.TemporaryDirectory() as d, patch.object(live.os,"geteuid",return_value=0), patch.object(live,"private",side_effect=lambda x:Path(x)), patch.object(live,"read",side_effect=lambda p:json.loads(p.read_text())):
            live.lifecycle(d,"plan")
            p=Path(d)/live.PROVIDER/"transport-binding.json"
            p.write_text("{}")
            with self.assertRaisesRegex(ValueError,"SCOPE_OR_TRANSPORT_DRIFT"): live.lifecycle(d,"status")
    def test_provider_denied(self):
        with self.assertRaisesRegex(ValueError,"UNSUPPORTED_INSTALLED_TRANSPORT"):
            transport.run("claude",None,None,None)
