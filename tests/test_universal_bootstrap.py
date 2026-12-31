import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from universal_bootstrap import build_plan


class BootstrapTest(unittest.TestCase):

    def setUp(self):
        self.host = {
            "blockers": [],
            "apt_candidates": [],
            "missing_commands": [],
        }

    def test_existing_runtime(self):
        p = build_plan(self.host, True, True, True)
        self.assertEqual(
            p["status"], "RUNTIME_INVENTORY_PASS"
        )
        self.assertEqual(p["actions"], [])

    def test_clean_host(self):
        self.host["apt_candidates"] = [
            "bubblewrap", "fontconfig"
        ]
        p = build_plan(self.host, False, False, False)
        self.assertEqual(p["status"], "PROVISION_PENDING")
        self.assertEqual(len(p["actions"]), 4)
        self.assertTrue(
            p["actions"][0]["approval_required"]
        )

    def test_missing_node(self):
        p = build_plan(self.host, False, True, True)
        self.assertEqual(
            p["actions"][0]["action"],
            "PREPARE_PINNED_NODE",
        )

    def test_missing_browser(self):
        p = build_plan(self.host, True, False, True)
        self.assertEqual(
            p["actions"][0]["action"],
            "PREPARE_BROWSER_RUNTIME",
        )

    def test_missing_agent(self):
        p = build_plan(self.host, True, True, False)
        self.assertEqual(
            p["actions"][0]["action"],
            "PREPARE_AI_RUNTIME",
        )

    def test_blocked_host(self):
        self.host["blockers"] = ["INSUFFICIENT_DISK"]
        p = build_plan(self.host, False, False, False)
        self.assertEqual(p["status"], "BLOCKED")
        self.assertEqual(p["actions"], [])

    def test_no_authorization(self):
        p = build_plan(self.host, True, True, True)
        self.assertFalse(p["host_modified"])
        self.assertFalse(p["execution_authorized"])
        self.assertFalse(
            p["production_release_authorized"]
        )
        self.assertTrue(
            p["independent_host_acceptance_required"]
        )


if __name__ == "__main__":
    unittest.main()
