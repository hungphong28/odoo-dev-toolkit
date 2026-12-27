import sys
import unittest
import tempfile
import shutil
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import foundation_hardening as h

class Hardening(unittest.TestCase):
    def test_provider_parity(self):
        a = h.select("odoo", "codex")
        self.assertEqual(a, h.select("odoo", "claude"))
        self.assertEqual(a, h.select("odoo", "gemini"))
        self.assertEqual(len(a), 3)
    def test_unknown(self):
        for task, provider in [("unknown", "codex"), ("odoo", "unknown")]:
            with self.assertRaises(ValueError): h.select(task, provider)
    def mutate(self, path, change):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ("knowledge", "skills", "standards"):
                shutil.copytree(ROOT/name, root/name)
            p = root/path
            data = json.loads(p.read_text()); change(data); p.write_text(json.dumps(data))
            with self.assertRaises(ValueError): h.validate(root)
    def test_mandatory(self):
        self.mutate("standards/task-skills.json", lambda d: d["always"].pop())
    def test_fake_approval(self):
        self.mutate("knowledge/provenance.json", lambda d: d["observations"][0].update(approval="approved"))
    def test_fake_revision(self):
        self.mutate("knowledge/registry.json", lambda d: d["sources"][0].update(revision="fake"))
    def test_unknown_skill(self):
        self.mutate("standards/task-skills.json", lambda d: d["tasks"]["odoo"].append("missing"))
if __name__ == "__main__": unittest.main()
