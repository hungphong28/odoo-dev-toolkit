import sys
import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parents[1]
        / "distribution"
    ),
)

from provision_install import install


class InstallerTest(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.args = SimpleNamespace(
            prefix=Path(self.temp.name),
            package=Path("/tmp/toolkit.tar.gz"),
            sha256="a" * 64,
            approve_runtime_provision=True,
            node_artifact=None,
            node_sha256=None,
            ai_artifact=None,
            ai_sha256=None,
            stage_only=True,
        )

        self.calls = []

        self.results = [
            {
                "release_id": "b" * 64,
                "production_release_authorized": False,
            },
            {
                "status": "PROVISION_COMPLETE",
                "completed_actions": [],
                "host_packages_changed": False,
                "execution_authorized": False,
                "production_release_authorized": False,
            },
            {
                "status": "RUNTIME_INVENTORY_PASS",
                "actions": [],
            },
        ]

    def runner(self, command):
        self.calls.append(command)
        return self.results.pop(0)

    def test_stage_only(self):
        result = install(self.args, self.runner)

        self.assertEqual(len(self.calls), 3)
        self.assertFalse(result["activated"])

    def test_approval_required(self):
        self.args.approve_runtime_provision = False

        with self.assertRaises(ValueError):
            install(self.args, self.runner)

        self.assertEqual(self.calls, [])

    def test_invalid_digest(self):
        self.args.sha256 = "invalid"

        with self.assertRaises(ValueError):
            install(self.args, self.runner)

        self.assertEqual(self.calls, [])

    def test_incomplete_artifact(self):
        self.args.node_artifact = Path("/tmp/node.tar.xz")

        with self.assertRaises(ValueError):
            install(self.args, self.runner)

        self.assertEqual(self.calls, [])

    def test_provision_failure_stops_activation(self):
        self.args.stage_only = False
        self.results[1]["status"] = "PROVISION_BLOCKED"

        with self.assertRaises(ValueError):
            install(self.args, self.runner)

        self.assertEqual(len(self.calls), 2)

    def test_acceptance_failure_stops_activation(self):
        self.args.stage_only = False
        self.results[2]["actions"] = ["PENDING"]

        with self.assertRaises(ValueError):
            install(self.args, self.runner)

        self.assertEqual(len(self.calls), 3)

    def test_runtime_arguments(self):
        self.args.node_artifact = Path("/tmp/node.tar.xz")
        self.args.node_sha256 = "c" * 64

        install(self.args, self.runner)

        self.assertIn("--node-artifact", self.calls[1])
        self.assertIn("c" * 64, self.calls[1])

    def test_no_execution_authority(self):
        self.results[1]["execution_authorized"] = True

        with self.assertRaises(ValueError):
            install(self.args, self.runner)

        self.assertEqual(len(self.calls), 2)


if __name__ == "__main__":
    unittest.main()
