import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from node_runtime_integrity import verify_inventory


class IntegrityTest(unittest.TestCase):

    def setUp(self):
        self.reference = {
            "bin": ("directory", 0o755),
            "bin/node": ("file", 0o755, "abc"),
            "bin/npm": ("symlink", "../lib/npm.js"),
        }

    def test_exact_inventory(self):
        verify_inventory(
            self.reference, dict(self.reference)
        )

    def test_modified_binary(self):
        actual = dict(self.reference)
        actual["bin/node"] = (
            "file", 0o755, "changed"
        )

        with self.assertRaisesRegex(
            ValueError, "RUNTIME_CONTENT_MISMATCH"
        ):
            verify_inventory(self.reference, actual)

    def test_modified_permissions(self):
        actual = dict(self.reference)
        actual["bin/node"] = (
            "file", 0o777, "abc"
        )

        with self.assertRaises(ValueError):
            verify_inventory(self.reference, actual)

    def test_modified_symlink(self):
        actual = dict(self.reference)
        actual["bin/npm"] = (
            "symlink", "/tmp/foreign"
        )

        with self.assertRaises(ValueError):
            verify_inventory(self.reference, actual)

    def test_missing_file(self):
        actual = dict(self.reference)
        del actual["bin/node"]

        with self.assertRaises(ValueError):
            verify_inventory(self.reference, actual)

    def test_unexpected_file(self):
        actual = dict(self.reference)
        actual["foreign"] = (
            "file", 0o644, "abc"
        )

        with self.assertRaises(ValueError):
            verify_inventory(self.reference, actual)


if __name__ == "__main__":
    unittest.main()
