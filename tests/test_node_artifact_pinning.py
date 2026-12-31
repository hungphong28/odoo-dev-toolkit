import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from universal_provision import (
    next_action,
    ProvisionError,
)

from node_manifest_verify import ARTIFACT_SHA256


class NodePinningTest(unittest.TestCase):

    def setUp(self):
        self.plan = {
            "status": "PROVISION_PENDING",
            "actions": [{
                "action": "PREPARE_PINNED_NODE",
            }],
        }

    def test_unapproved_digest_rejected(self):
        with self.assertRaisesRegex(
            ProvisionError,
            "UNAPPROVED_NODE_ARTIFACT",
        ):
            next_action(
                self.plan,
                True,
                node_artifact=Path("/tmp/node.tar.xz"),
                node_digest="a" * 64,
            )

    def test_approved_digest_accepted(self):
        command = next_action(
            self.plan,
            True,
            node_artifact=Path("/tmp/node.tar.xz"),
            node_digest=ARTIFACT_SHA256,
        )

        self.assertIn(ARTIFACT_SHA256, command)


if __name__ == "__main__":
    unittest.main()
