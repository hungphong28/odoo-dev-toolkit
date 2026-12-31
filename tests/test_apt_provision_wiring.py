import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from universal_provision import (
    next_action,
    provision,
    ProvisionError,
)


class AptWiringTest(unittest.TestCase):

    def setUp(self):
        self.pending = {
            "status": "PROVISION_PENDING",
            "actions": [{
                "action": "REVIEW_SYSTEM_PACKAGES",
                "packages": ["bubblewrap"],
            }],
        }

        self.ready = {
            "status": "RUNTIME_INVENTORY_PASS",
            "actions": [],
        }

    def test_unapproved_system_action(self):
        with self.assertRaises(ProvisionError):
            next_action(self.pending, True)

    def test_independent_qa_required(self):
        with self.assertRaises(ProvisionError):
            next_action(
                self.pending,
                True,
                system_approval=Path("/tmp/approved.json"),
            )

    def test_approved_system_action(self):
        command = next_action(
            self.pending,
            True,
            system_approval=Path("/tmp/approved.json"),
            independent_qa=True,
        )

        self.assertIn("bubblewrap", command)
        self.assertIn("--approved-transaction", command)
        self.assertIn("--independent-host-qa", command)

    def test_integrated_system_action(self):
        plans = iter([
            self.pending,
            self.ready,
            self.ready,
        ])

        calls = []

        result = provision(
            lambda: next(plans),
            calls.append,
            approved=True,
            system_approval=Path("/tmp/approved.json"),
            independent_qa=True,
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(
            result["status"],
            "PROVISION_COMPLETE",
        )

        self.assertTrue(
            result["host_packages_changed"]
        )

        self.assertFalse(
            result["execution_authorized"]
        )


if __name__ == "__main__":
    unittest.main()
