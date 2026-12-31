import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from apt_executor import (
    verify_postcondition,
    pinned_command,
)


class ExecutorTest(unittest.TestCase):

    def test_exact_install(self):
        verify_postcondition(
            {"existing": "1"},
            {"existing": "1", "new": "2"},
            {"new": "2"},
        )

    def test_existing_upgrade(self):
        with self.assertRaises(ValueError):
            verify_postcondition(
                {"existing": "1"},
                {"existing": "2"},
                {},
            )

    def test_existing_removal(self):
        with self.assertRaises(ValueError):
            verify_postcondition(
                {"existing": "1"},
                {},
                {},
            )

    def test_unapproved_install(self):
        with self.assertRaises(ValueError):
            verify_postcondition(
                {},
                {"foreign": "1"},
                {},
            )

    def test_version_drift(self):
        with self.assertRaises(ValueError):
            verify_postcondition(
                {},
                {"new": "3"},
                {"new": "2"},
            )

    def test_pinned_arguments(self):
        command = pinned_command(
            {"bubblewrap": "0.11.0"},
            False,
        )

        self.assertIn(
            "bubblewrap=0.11.0", command
        )

        self.assertIn("--no-remove", command)
        self.assertIn("--no-upgrade", command)

    def test_noop(self):
        verify_postcondition(
            {"existing": "1"},
            {"existing": "1"},
            {},
        )


if __name__ == "__main__":
    unittest.main()
