import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from browser_runtime_integrity import compare


class BrowserIntegrityTest(unittest.TestCase):

    def setUp(self):
        self.baseline = {
            "node_modules/a": ["file", 420, 10, "hash"],
            "browsers/b": ["file", 493, 20, "hash2"],
        }

    def test_exact(self):
        compare(self.baseline, dict(self.baseline))

    def test_modified_content(self):
        actual = dict(self.baseline)
        actual["node_modules/a"] = [
            "file", 420, 10, "changed"
        ]

        with self.assertRaises(ValueError):
            compare(self.baseline, actual)

    def test_missing(self):
        actual = dict(self.baseline)
        actual.pop("browsers/b")

        with self.assertRaises(ValueError):
            compare(self.baseline, actual)

    def test_extra(self):
        actual = dict(self.baseline)
        actual["browsers/foreign"] = ["directory", 493]

        with self.assertRaises(ValueError):
            compare(self.baseline, actual)

    def test_mode_drift(self):
        actual = dict(self.baseline)
        actual["browsers/b"] = [
            "file", 420, 20, "hash2"
        ]

        with self.assertRaises(ValueError):
            compare(self.baseline, actual)


if __name__ == "__main__":
    unittest.main()
