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



class BrowserDependencyTest(unittest.TestCase):

    def setUp(self):
        from universal_host_preflight import (
            BROWSER_PACKAGE_GROUPS,
        )
        self.groups = BROWSER_PACKAGE_GROUPS
        self.available = {
            p for group in self.groups for p in group
        }
        self.installed = {
            group[0] for group in self.groups
        }

    def plan(self, apparmor=False):
        from universal_host_preflight import (
            browser_dependency_plan,
        )
        return browser_dependency_plan(
            self.installed, self.available, apparmor
        )

    def test_existing_dependencies_noop(self):
        self.assertEqual(self.plan()["packages"], [])

    def test_clean_host(self):
        self.installed.clear()
        result = self.plan()
        self.assertEqual(
            len(result["packages"]), len(self.groups)
        )
        self.assertEqual(result["unresolved"], [])

    def test_t64_preferred(self):
        self.installed.remove("libasound2t64")
        self.assertEqual(
            self.plan()["packages"], ["libasound2t64"]
        )

    def test_legacy_package_fallback(self):
        self.installed.remove("libasound2t64")
        self.available.remove("libasound2t64")
        self.assertEqual(
            self.plan()["packages"], ["libasound2"]
        )

    def test_existing_legacy_package(self):
        self.installed.remove("libasound2t64")
        self.installed.add("libasound2")
        self.assertEqual(self.plan()["packages"], [])

    def test_missing_repository_package(self):
        self.installed.remove("libasound2t64")
        self.available -= {"libasound2t64", "libasound2"}
        self.assertEqual(
            self.plan()["unresolved"], ["libasound2t64"]
        )

    def test_apparmor_required(self):
        self.available.add("apparmor")
        self.assertEqual(
            self.plan(True)["packages"], ["apparmor"]
        )

    def test_apparmor_not_required(self):
        self.available.add("apparmor")
        self.assertEqual(self.plan(False)["packages"], [])

    def test_browser_packages_integrated(self):
        info = HostPreflightTest()
        info.setUp()
        info.info["browser_dependencies"] = {
            "packages": ["libgbm1"],
            "unresolved": [],
        }
        result = evaluate(info.info)
        self.assertEqual(
            result["status"], "DEPENDENCIES_PENDING"
        )
        self.assertEqual(
            result["apt_candidates"], ["libgbm1"]
        )

    def test_unavailable_packages_block(self):
        info = HostPreflightTest()
        info.setUp()
        info.info["browser_dependencies"] = {
            "packages": [],
            "unresolved": ["libgbm1"],
        }
        self.assertEqual(
            evaluate(info.info)["status"], "BLOCKED"
        )



class BrowserInventoryParserTest(unittest.TestCase):

    def test_actual_dpkg_tab_output(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from universal_host_preflight import (
            browser_dependency_inventory,
            BROWSER_PACKAGE_GROUPS,
        )

        installed = "".join(
            group[0] + "\tinstalled\n"
            for group in BROWSER_PACKAGE_GROUPS
        )

        installed += "apparmor\tinstalled\n"

        with patch(
            "universal_host_preflight.subprocess.run",
            return_value=SimpleNamespace(stdout=installed),
        ) as runner:
            result = browser_dependency_inventory()

        self.assertEqual(result["packages"], [])
        self.assertEqual(result["unresolved"], [])
        self.assertEqual(runner.call_count, 1)


if __name__ == "__main__":
    unittest.main()
