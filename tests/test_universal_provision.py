import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from universal_provision import (
    ProvisionError, next_action, provision
)


def ready():
    return {
        "status": "RUNTIME_INVENTORY_PASS",
        "actions": [],
    }


def pending(action):
    return {
        "status": "PROVISION_PENDING",
        "actions": [{"action": action}],
    }


class ProvisionTest(unittest.TestCase):

    def test_ready_noop(self):
        calls = []
        result = provision(ready, calls.append, True)
        self.assertEqual(calls, [])
        self.assertEqual(
            result["status"], "PROVISION_COMPLETE"
        )

    def test_approval_required(self):
        with self.assertRaisesRegex(
            ProvisionError, "APPROVAL_REQUIRED"
        ):
            next_action(
                pending("PREPARE_BROWSER_RUNTIME"),
                False,
            )

    def test_system_packages_blocked(self):
        with self.assertRaisesRegex(
            ProvisionError, "MAINTENANCE_REQUIRED"
        ):
            next_action(
                pending("REVIEW_SYSTEM_PACKAGES"),
                True,
            )

    def test_node_artifact_gate(self):
        with self.assertRaisesRegex(
            ProvisionError, "NODE_INSTALL_REQUIRED"
        ):
            next_action(
                pending("PREPARE_PINNED_NODE"),
                True,
            )

    def test_verified_node_command(self):
        command = next_action(
            pending("PREPARE_PINNED_NODE"),
            True,
            node_artifact=Path("/tmp/node.tar.xz"),
            node_digest="e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17",
        )
        self.assertIn(
            'e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17',
            command,
        )
        self.assertEqual(
            command[-1],
            "/opt/max-ai-runtime-v050",
        )

    def test_invalid_node_digest(self):
        with self.assertRaisesRegex(
            ProvisionError, "NODE_INSTALL_REQUIRED"
        ):
            next_action(
                pending("PREPARE_PINNED_NODE"),
                True,
                node_artifact=Path("/tmp/node.tar.xz"),
                node_digest="invalid",
            )

    def test_node_execution_sequence(self):
        states = iter([
            pending("PREPARE_PINNED_NODE"),
            ready(),
            ready(),
        ])

        calls = []

        result = provision(
            lambda: next(states),
            calls.append,
            True,
            node_artifact=Path("/tmp/node.tar.xz"),
            node_digest="e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17",
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(
            result["completed_actions"],
            ["PREPARE_PINNED_NODE"],
        )

    def test_browser_command(self):
        command = next_action(
            pending("PREPARE_BROWSER_RUNTIME"),
            True,
        )
        self.assertEqual(command[-1], "--prepare")

    def test_agent_requires_artifact(self):
        with self.assertRaisesRegex(
            ProvisionError, "AI_ARTIFACT_REQUIRED"
        ):
            next_action(
                pending("PREPARE_AI_RUNTIME"),
                True,
            )

    def test_agent_invalid_digest(self):
        with self.assertRaisesRegex(
            ProvisionError, "AI_ARTIFACT_REQUIRED"
        ):
            next_action(
                pending("PREPARE_AI_RUNTIME"),
                True, Path("/tmp/agy"), "invalid",
            )

    def test_agent_verified_command(self):
        command = next_action(
            pending("PREPARE_AI_RUNTIME"),
            True, Path("/tmp/agy"), "a" * 64,
        )
        self.assertEqual(command[-1], "a" * 64)

    def test_unknown_action(self):
        with self.assertRaisesRegex(
            ProvisionError, "UNKNOWN_PROVISION_ACTION"
        ):
            next_action(pending("ARBITRARY_COMMAND"), True)

    def test_blocked_host(self):
        with self.assertRaisesRegex(
            ProvisionError, "HOST_PREFLIGHT_BLOCKED"
        ):
            next_action({"status": "BLOCKED"}, True)

    def test_successful_action(self):
        states = iter([
            pending("PREPARE_BROWSER_RUNTIME"),
            ready(),
            ready(),
        ])
        calls = []

        result = provision(
            lambda: next(states), calls.append, True
        )

        self.assertEqual(len(calls), 1)
        self.assertEqual(
            result["completed_actions"],
            ["PREPARE_BROWSER_RUNTIME"],
        )

    def test_stop_on_no_progress(self):
        calls = []

        with self.assertRaisesRegex(
            ProvisionError, "POST_ACTION_VALIDATION_FAILED"
        ):
            provision(
                lambda: pending(
                    "PREPARE_BROWSER_RUNTIME"
                ),
                calls.append,
                True,
            )

        self.assertEqual(len(calls), 1)

    def test_stop_on_runner_failure(self):
        def fail(command):
            raise RuntimeError("RUNNER_FAILED")

        with self.assertRaisesRegex(
            RuntimeError, "RUNNER_FAILED"
        ):
            provision(
                lambda: pending(
                    "PREPARE_BROWSER_RUNTIME"
                ),
                fail,
                True,
            )

    def test_no_execution_authority(self):
        result = provision(ready, lambda _: None, True)

        self.assertFalse(result["execution_authorized"])
        self.assertFalse(
            result["production_release_authorized"]
        )


if __name__ == "__main__":
    unittest.main()
