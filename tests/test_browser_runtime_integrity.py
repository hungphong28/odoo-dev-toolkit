import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from browser_runtime_integrity import compare, portable_entries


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



class PortableMetadataTest(unittest.TestCase):

    def entries(self, name):
        return {
            "browsers/.links": ["directory", 493],
            "browsers/.links/" + name: [
                "file", 420, 42, "metadata-hash"
            ],
            "browsers/chrome": [
                "file", 493, 100, "chrome-hash"
            ],
        }

    def test_portable_metadata(self):
        compare(
            portable_entries(self.entries("a" * 40)),
            portable_entries(self.entries("b" * 40)),
        )

    def test_extra_metadata_denied(self):
        data = self.entries("a" * 40)
        data["browsers/.links/foreign"] = [
            "file", 420, 1, "x"
        ]
        with self.assertRaises(ValueError):
            portable_entries(data)

    def test_invalid_name_denied(self):
        with self.assertRaises(ValueError):
            portable_entries(self.entries("foreign"))

    def test_executable_metadata_denied(self):
        data = self.entries("a" * 40)
        data["browsers/.links/" + "a" * 40][1] = 493
        with self.assertRaises(ValueError):
            portable_entries(data)

    def test_symlink_metadata_denied(self):
        data = self.entries("a" * 40)
        data["browsers/.links/" + "a" * 40] = [
            "symlink", "/tmp/foreign"
        ]
        with self.assertRaises(ValueError):
            portable_entries(data)

    def test_runtime_hash_remains_strict(self):
        expected = self.entries("a" * 40)
        actual = self.entries("b" * 40)
        actual["browsers/chrome"][3] = "modified"
        with self.assertRaises(ValueError):
            compare(
                portable_entries(expected),
                portable_entries(actual),
            )


if __name__ == "__main__":
    unittest.main()
