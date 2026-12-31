import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from universal_host_preflight import (
    BASE_COMMANDS, RUNTIME_COMMANDS, evaluate
)


class HostPreflightTest(unittest.TestCase):

    def setUp(self):
        self.info = {
            "uid": 0,
            "os_id": "ubuntu",
            "architecture": "x86_64",
            "python": [3, 12],
            "systemd": True,
            "sqlite_fts5": True,
            "disk_available_mb": 8192,
            "memory_available_mb": 2048,
            "commands": {
                name: True
                for name in BASE_COMMANDS + RUNTIME_COMMANDS
            },
        }

    def test_ready(self):
        self.assertEqual(
            evaluate(self.info)["status"],
            "PREFLIGHT_PASS",
        )

    def test_debian(self):
        self.info["os_id"] = "debian"
        self.test_ready()

    def test_missing_dependencies(self):
        self.info["commands"]["bwrap"] = False
        self.info["commands"]["fc-match"] = False
        self.info["commands"]["node"] = False
        result = evaluate(self.info)
        self.assertEqual(
            result["status"], "DEPENDENCIES_PENDING"
        )
        self.assertEqual(
            result["apt_candidates"],
            ["bubblewrap", "fontconfig"],
        )
        self.assertTrue(result["portable_node_required"])

    def test_blockers(self):
        cases = (
            ("uid", 1000, "ROOT_REQUIRED"),
            ("os_id", "fedora", "UNSUPPORTED_OS"),
            ("architecture", "aarch64",
             "UNSUPPORTED_ARCHITECTURE"),
            ("python", [3, 9], "PYTHON_310_REQUIRED"),
            ("systemd", False, "SYSTEMD_REQUIRED"),
            ("sqlite_fts5", False, "SQLITE_FTS5_REQUIRED"),
            ("disk_available_mb", 2048,
             "INSUFFICIENT_DISK"),
            ("memory_available_mb", 512,
             "INSUFFICIENT_MEMORY"),
        )
        for field, value, blocker in cases:
            with self.subTest(field=field):
                info = copy.deepcopy(self.info)
                info[field] = value
                result = evaluate(info)
                self.assertEqual(result["status"], "BLOCKED")
                self.assertIn(blocker, result["blockers"])

    def test_blockers_precede_dependencies(self):
        self.info["disk_available_mb"] = 1024
        self.info["commands"]["bwrap"] = False
        self.assertEqual(
            evaluate(self.info)["status"], "BLOCKED"
        )

    def test_no_execution_authority(self):
        result = evaluate(self.info)
        self.assertFalse(result["host_modified"])
        self.assertFalse(result["execution_authorized"])


if __name__ == "__main__":
    unittest.main()
