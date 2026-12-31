import sys
import unittest

from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

import universal_bootstrap as bootstrap


class BootstrapGuardTest(unittest.TestCase):

    def test_unverified_node_not_executed(self):
        with patch(
            "node_manifest_verify.ready",
            return_value=False,
        ), patch(
            "universal_bootstrap._probe"
        ) as runner:
            result = bootstrap.probe([
                str(bootstrap.NODE_ROOT / "bin/node"),
                "--version",
            ])

            self.assertFalse(result["ok"])
            runner.assert_not_called()

    def test_unverified_npm_not_executed(self):
        with patch(
            "node_manifest_verify.ready",
            return_value=False,
        ), patch(
            "universal_bootstrap._probe"
        ) as runner:
            result = bootstrap.probe([
                str(bootstrap.NODE_ROOT / "bin/npm"),
                "--version",
            ])

            self.assertFalse(result["ok"])
            runner.assert_not_called()

    def test_verified_node_allowed(self):
        with patch(
            "node_manifest_verify.ready",
            return_value=True,
        ), patch(
            "universal_bootstrap._probe",
            return_value={
                "ok": True,
                "output": "v24.24.0",
            },
        ) as runner:
            result = bootstrap.probe([
                str(bootstrap.NODE_ROOT / "bin/node"),
                "--version",
            ])

            self.assertTrue(result["ok"])
            runner.assert_called_once()


if __name__ == "__main__":
    unittest.main()
