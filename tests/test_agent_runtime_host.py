import os, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import agent_runtime_host as h
import agent_subscription_live as live

class Runtime(unittest.TestCase):
    def test_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"file"; p.write_bytes(b"fixture")
            self.assertEqual(h.sha_file(p),h.hashlib.sha256(b"fixture").hexdigest())
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"file"; p.symlink_to("/etc/passwd")
            with self.assertRaises(OSError): h.sha_file(p)
    def test_mismatch_no_identity(self):
        with tempfile.TemporaryDirectory() as d, patch.object(h.os,"geteuid",return_value=0), patch.object(h.pwd,"getpwnam") as u:
            p=Path(d)/"file"; p.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError,"ARTIFACT_HASH_MISMATCH"):h.install(p,"0"*64)
            u.assert_not_called()
    def test_managed_path(self):
        self.assertEqual(live.transport.AGY,str(h.AGY))
        self.assertNotIn(str(h.HOME),str(h.AGY))
    def test_host_runtime_drift(self):
        with tempfile.TemporaryDirectory() as d, patch.object(live.os,"geteuid",return_value=0), patch.object(live,"private",side_effect=lambda x:Path(x)), patch.object(live,"read",side_effect=lambda p:json.loads(p.read_text())), patch.object(live,"host") as host, patch.object(live.transport,"run") as run:
            host.return_value=(None,(),{"uid":123,"sha256":"a"*64})
            live.lifecycle(d,"plan")
            live.lifecycle(d,"offline")
            host.return_value=(None,(),{"uid":124,"sha256":"a"*64})
            with self.assertRaisesRegex(ValueError,"OFFLINE_OR_RUNTIME_DRIFT"):
                live.lifecycle(d,"approve","APPROVE PROJECT SYNTHETIC LIVE")
            self.assertEqual(run.call_count,1)
            self.assertFalse((Path(d)/live.PROVIDER/"grant.json").exists())
    def test_profile_in_binding(self):
        self.assertIn("agent_runtime_host.py",live.binding()[2]["transport_sha256"])
