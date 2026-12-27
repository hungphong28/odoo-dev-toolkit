import importlib.util
import unittest
import tempfile
import json
from pathlib import Path
spec = importlib.util.spec_from_file_location("knowledge", Path(__file__).resolve().parents[1]/"lib/knowledge_v050.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
class TestKnowledge(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(m.load()["sources"]), 23)
    def test_skills(self):
        self.assertEqual(len(m.discover()), 30)
    def test_unapproved(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/"knowledge").mkdir()
            data=m.load(); data["sources"][0]["status"]="approved"
            (root/"knowledge/registry.json").write_text(json.dumps(data))
            with self.assertRaises(ValueError): m.load(root)
if __name__ == "__main__": unittest.main()
