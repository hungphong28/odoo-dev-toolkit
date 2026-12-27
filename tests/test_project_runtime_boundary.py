import copy
import hashlib
import pathlib
import tempfile
import unittest

from native_approval_v050 import (
    ApprovalStore,
    fingerprint,
)

from native_authority_v050 import Authority

from native_context_binding_v050 import (
    bind,
    verify_binding,
)

from test_native_context_adapter_v050 import (
    NativeContextAdapterTest,
)


class ProjectRuntimeBoundaryTest(unittest.TestCase):

    def setUp(self):

        self.fixture = NativeContextAdapterTest(
            "test_codex"
        )
        self.fixture.setUp()

        self.addCleanup(
            self.fixture.doCleanups
        )

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = pathlib.Path(self.temp.name)

        self.store = ApprovalStore(
            self.root / "approvals.sqlite"
        )
        self.addCleanup(self.store.close)

        self.authority = Authority(
            self.root / "authority.sqlite"
        )
        self.addCleanup(self.authority.close)

    def args(self):

        f = self.fixture
        prepared = f.make()

        return (
            prepared,
            f.bundle,
            f.provider,
            f.project,
            f.task,
            f.commit,
            f.bundle["bundle_sha256"],
            prepared["scope_sha256"],
            f.task_text,
        )

    def binding(self):

        args = self.args()
        result = bind(*args)

        verified = verify_binding(
            result,
            result["scope_fingerprint"],
            *args,
        )

        self.assertTrue(
            verified["binding_verified"]
        )

        return result

    def legacy_scope(self):

        return {
            "task": "offline-fixture",
            "provider": "codex",
            "bundle_sha256":
                hashlib.sha256(
                    b"synthetic fixture"
                ).hexdigest(),
            "runner_sha256": "a" * 64,
            "mode": "INLINE_READ_ONLY",
        }

    def test_project_scope_not_native_approval(self):

        binding = self.binding()

        with self.assertRaises(ValueError):
            fingerprint(binding["scope"])

    def test_project_scope_not_reservable(self):

        binding = self.binding()

        with self.assertRaises(ValueError):
            self.store.reserve(
                binding["scope_fingerprint"],
                binding["scope"],
            )

        count = self.store.db.execute(
            "select count(*) from approvals"
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_project_scope_not_grantable(self):

        binding = self.binding()

        with self.assertRaises(ValueError):
            self.authority.issue(
                binding["scope"],
                "APPROVE NATIVE MODEL",
            )

        count = self.authority.db.execute(
            "select count(*) from grants"
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_mode_change_not_authority(self):

        binding = self.binding()

        scope = copy.deepcopy(
            binding["scope"]
        )

        scope["mode"] = "INLINE_READ_ONLY"

        with self.assertRaises(ValueError):
            fingerprint(scope)

    def test_legacy_grant_wrong_scope(self):

        scope = self.legacy_scope()

        key = self.authority.issue(
            scope,
            "APPROVE NATIVE MODEL",
        )

        changed = dict(
            scope,
            provider="claude",
        )

        with self.assertRaises(PermissionError):
            self.authority.claim(
                key,
                changed,
            )

        self.authority.claim(key, scope)

        with self.assertRaises(PermissionError):
            self.authority.claim(key, scope)

    def test_legacy_reservation_reconciliation(self):

        scope = self.legacy_scope()
        approval = fingerprint(scope)

        self.store.reserve(
            approval,
            scope,
        )

        status = self.store.status(approval)

        self.assertEqual(
            status["state"],
            "RESERVED",
        )

        self.assertTrue(
            status["reconcile_required"]
        )

        self.assertFalse(
            status["execution_authorized"]
        )

        self.store.start(
            approval,
            scope,
        )

        status = self.store.status(approval)

        self.assertEqual(
            status["state"],
            "RUNNING",
        )

        self.assertTrue(
            status["reconcile_required"]
        )

        self.assertFalse(
            status["execution_authorized"]
        )

    def test_prompt_drift_before_grant_claim(self):

        scope = self.legacy_scope()

        key = self.authority.issue(
            scope,
            "APPROVE NATIVE MODEL",
        )

        def forbidden(*args, **kwargs):
            raise AssertionError(
                "DISPATCH_MUST_NOT_RUN"
            )

        with self.assertRaisesRegex(
            ValueError,
            "prompt drift",
        ):

            self.authority.execute(
                key,
                scope,
                "modified prompt",
                self.store,
                None,
                self.root,
                forbidden,
            )

        state = self.authority.db.execute(
            "select state from grants"
        ).fetchone()[0]

        self.assertEqual(state, "READY")

        count = self.store.db.execute(
            "select count(*) from approvals"
        ).fetchone()[0]

        self.assertEqual(count, 0)

    def test_all_providers_offline_only(self):

        for provider in (
            "codex",
            "claude",
            "antigravity",
        ):

            self.fixture.provider = provider

            result = self.binding()

            self.assertEqual(
                result["scope"]["provider"],
                provider,
            )

            self.assertFalse(
                result["approval_reserved"]
            )

            self.assertFalse(
                result["provider_invoked"]
            )

            self.assertFalse(
                result["scope"][
                    "execution_authorized"
                ]
            )

            self.assertFalse(
                result["scope"][
                    "external_transfer_authorized"
                ]
            )


if __name__ == "__main__":
    unittest.main()
