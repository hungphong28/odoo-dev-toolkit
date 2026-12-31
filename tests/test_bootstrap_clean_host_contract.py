import sys
import unittest

from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

import universal_bootstrap as b


class CleanHostContractTest(unittest.TestCase):

    def test_missing_node_returns_mapping(self):
        with patch(
            "node_manifest_verify.ready",
            return_value=False,
        ), patch(
            "universal_bootstrap._probe"
        ) as runner:

            node = b.probe([
                str(b.NODE_ROOT / "bin/node"),
                "--version",
            ])

            npm = b.probe([
                str(b.NODE_ROOT / "bin/npm"),
                "--version",
            ])

            self.assertIsInstance(node, dict)
            self.assertIsInstance(npm, dict)

            ready = (
                node["ok"] and npm["ok"]
                and node["output"] == b.NODE_VERSION
                and npm["output"] == b.NPM_VERSION
            )

            self.assertFalse(ready)
            runner.assert_not_called()

            plan = b.build_plan(
                {
                    "blockers": [],
                    "apt_candidates": [],
                    "missing_commands": ["node", "npm"],
                },
                ready,
                False,
                False,
            )

            self.assertEqual(
                plan["status"],
                "PROVISION_PENDING",
            )

            self.assertEqual(
                plan["actions"][0]["action"],
                "PREPARE_PINNED_NODE",
            )


if __name__ == "__main__":
    unittest.main()
