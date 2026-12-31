import sys
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from system_dependency_install import installed_packages


class DpkgInventoryTest(unittest.TestCase):

    def test_real_tab_separator(self):
        output = (
            "bubblewrap\tinstalled\n"
            "fontconfig\tinstalled\n"
            "old-package\tconfig-files\n"
        )

        with patch(
            "system_dependency_install.subprocess.run",
            return_value=SimpleNamespace(stdout=output),
        ):
            self.assertEqual(
                installed_packages(),
                {"bubblewrap", "fontconfig"},
            )

    def test_unclean_state_rejected(self):
        with patch(
            "system_dependency_install.subprocess.run",
            return_value=SimpleNamespace(
                stdout="example\thalf-configured\n"
            ),
        ):
            with self.assertRaisesRegex(
                ValueError, "DPKG_STATE_NOT_CLEAN"
            ):
                installed_packages()

    def test_real_host_inventory(self):
        result = installed_packages()
        self.assertIn("dpkg", result)
        self.assertIn("bubblewrap", result)
        self.assertIn("fontconfig", result)


if __name__ == "__main__":
    unittest.main()
