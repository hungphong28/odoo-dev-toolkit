import sys
import unittest
from unittest.mock import patch

import native_controller_v050
import native_native_chain_cli_v050
import native_runtime_cli_v050
import native_runtime_reconcile_v050
import native_runner_v050
import project_live_cli_v050


class PublicLegacyBoundary(unittest.TestCase):

    def test_direct_legacy_runner_is_denied(self):
        with self.assertRaisesRegex(
            PermissionError,
            "LEGACY_HOST_RUNTIME_NOT_PROVISIONED"
        ):
            native_runner_v050.execute(
                "antigravity", {}, "fixture",
                None, None, None
            )

    def test_legacy_cli_approval_is_denied(self):
        cases = [
            (
                native_controller_v050.main,
                ["native", "approve", "fixture", "codex"]
            ),
            (
                native_native_chain_cli_v050.main,
                ["native", "approve", "fixture"]
            ),
            (
                native_runtime_cli_v050.main,
                ["native", "approve", "fixture",
                 "--provider", "codex"]
            ),
            (
                project_live_cli_v050.main,
                ["native", "approve", "--root",
                 "/nonexistent-fixture", "--provider", "codex"]
            ),
        ]

        for entry, argv in cases:
            with self.subTest(entry=entry.__module__):
                with patch.object(sys, "argv", argv):
                    with self.assertRaisesRegex(
                        PermissionError,
                        "LEGACY_HOST_RUNTIME_NOT_PROVISIONED"
                    ):
                        entry()

    def test_legacy_reconciliation_cli_denied(self):
        with patch.object(sys, "argv", ["native", "fixture"]):
            with self.assertRaisesRegex(
                PermissionError,
                "LEGACY_HOST_RUNTIME_NOT_PROVISIONED"
            ):
                native_runtime_reconcile_v050.main()
