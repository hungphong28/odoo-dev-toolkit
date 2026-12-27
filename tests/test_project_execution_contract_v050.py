import copy
import hashlib
import json
import pathlib
import tempfile
import unittest

from unittest.mock import patch

from native_context_binding_v050 import bind

from project_execution_contract_v050 import (
    make_plan,
    verify_plan,
    save_checkpoint,
    load_checkpoint,
    reconcile_checkpoint,
)

from test_native_context_adapter_v050 import (
    NativeContextAdapterTest,
)


class ProjectExecutionContractTest(unittest.TestCase):

    def setUp(self):

        self.fixture = NativeContextAdapterTest(
            "test_codex"
        )
        self.fixture.setUp()

        self.addCleanup(
            self.fixture.doCleanups
        )

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = pathlib.Path(temp.name)

        self.criteria = [
            "Identify cancellation dependencies.",
            "Report missing context.",
        ]

        self.reset_binding()

    def reset_binding(self):

        f = self.fixture
        prepared = f.make()

        self.args = (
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

        self.binding = bind(*self.args)

        self.binding_hash = self.binding[
            "scope_fingerprint"
        ]

    def plan(self):

        return make_plan(
            self.binding,
            self.binding_hash,
            self.args,
            self.criteria,
        )

    def verify(self, plan, expected=None):

        return verify_plan(
            plan,
            expected or plan["plan_sha256"],
            self.binding,
            self.binding_hash,
            self.args,
            self.criteria,
        )

    def checkpoint(self, plan):

        path = self.root / "checkpoint.json"

        fingerprint = save_checkpoint(
            path, plan
        )

        return path, fingerprint

    def reconcile(self, path, fingerprint, plan):

        return reconcile_checkpoint(
            path,
            fingerprint,
            plan,
            plan["plan_sha256"],
            self.binding,
            self.binding_hash,
            self.args,
            self.criteria,
        )

    def test_all_providers(self):

        for provider in (
            "codex", "claude", "antigravity"
        ):

            self.fixture.provider = provider
            self.reset_binding()

            result = self.verify(self.plan())

            self.assertTrue(
                result["plan_verified"]
            )

            self.assertEqual(
                result["provider"], provider
            )

    def test_deterministic_plan(self):

        self.assertEqual(
            self.plan(), self.plan()
        )

    def test_empty_criteria(self):

        self.criteria = []

        with self.assertRaisesRegex(
            ValueError,
            "INVALID_ACCEPTANCE_CRITERIA",
        ):
            self.plan()

    def test_duplicate_criteria(self):

        self.criteria = ["Same", "Same"]

        with self.assertRaisesRegex(
            ValueError,
            "DUPLICATE_ACCEPTANCE_CRITERIA",
        ):
            self.plan()

    def test_sensitive_criteria(self):

        self.criteria = [
            'password = "synthetic-secret"'
        ]

        with self.assertRaisesRegex(
            ValueError,
            "SENSITIVE_ACCEPTANCE_CRITERIA",
        ):
            self.plan()

    def test_acceptance_drift(self):

        plan = self.plan()

        self.criteria = ["Changed criteria"]

        with self.assertRaisesRegex(
            ValueError,
            "EXECUTION_PLAN_DRIFT",
        ):
            self.verify(plan)

    def test_plan_tampering(self):

        plan = self.plan()

        plan["body"]["execution_authorized"] = True

        with self.assertRaisesRegex(
            ValueError,
            "EXECUTION_PLAN_MISMATCH",
        ):
            self.verify(plan)

    def test_runtime_contract_drift(self):

        plan = self.plan()

        with patch(
            "project_execution_contract_v050.file_sha256",
            return_value="0" * 64,
        ):

            with self.assertRaisesRegex(
                ValueError,
                "EXECUTION_PLAN_DRIFT",
            ):
                self.verify(plan)

    def test_checkpoint_roundtrip(self):

        plan = self.plan()

        path, fingerprint = self.checkpoint(plan)

        result = self.reconcile(
            path, fingerprint, plan
        )

        self.assertTrue(
            result["checkpoint_verified"]
        )

        self.assertEqual(
            result["next_action"],
            "REVIEW_REQUIRED",
        )

        self.assertFalse(
            result["automatic_resume"]
        )

    def test_checkpoint_no_source(self):

        path, fingerprint = self.checkpoint(
            self.plan()
        )

        raw = path.read_text()

        self.assertNotIn("return 42", raw)
        self.assertNotIn(
            self.fixture.task_text, raw
        )

        metadata = load_checkpoint(
            path, fingerprint
        )

        self.assertNotIn("prompt", metadata)
        self.assertNotIn("pages", metadata)

    def test_checkpoint_no_overwrite(self):

        plan = self.plan()

        path, fingerprint = self.checkpoint(plan)

        with self.assertRaises(FileExistsError):
            save_checkpoint(path, plan)

        self.assertEqual(
            hashlib.sha256(
                path.read_bytes()
            ).hexdigest(),
            fingerprint,
        )

    def test_checkpoint_tampering(self):

        path, fingerprint = self.checkpoint(
            self.plan()
        )

        path.write_text("{}")

        with self.assertRaisesRegex(
            ValueError,
            "CHECKPOINT_FINGERPRINT_MISMATCH",
        ):
            load_checkpoint(path, fingerprint)

    def test_checkpoint_permissions(self):

        path, fingerprint = self.checkpoint(
            self.plan()
        )

        path.chmod(0o644)

        with self.assertRaisesRegex(
            ValueError,
            "UNSAFE_CHECKPOINT_FILE",
        ):
            load_checkpoint(path, fingerprint)

    def test_checkpoint_symlink(self):

        path, fingerprint = self.checkpoint(
            self.plan()
        )

        link = self.root / "link.json"

        link.symlink_to(path)

        with self.assertRaises(OSError):
            load_checkpoint(link, fingerprint)

    def test_checkpoint_scope_replay(self):

        path, fingerprint = self.checkpoint(
            self.plan()
        )

        self.fixture.provider = "claude"
        self.reset_binding()

        changed = self.plan()

        with self.assertRaisesRegex(
            ValueError,
            "CHECKPOINT_SCOPE_MISMATCH",
        ):

            self.reconcile(
                path,
                fingerprint,
                changed,
            )

    def test_no_execution_authority(self):

        plan = self.plan()

        result = self.verify(plan)

        for key in (
            "approval_reserved",
            "execution_authorized",
            "external_transfer_authorized",
            "provider_invoked",
            "business_acceptance_verified",
        ):

            self.assertFalse(result[key])

    def test_live_state_denied(self):

        with self.assertRaisesRegex(
            ValueError,
            "INVALID_OFFLINE_STATE",
        ):

            save_checkpoint(
                self.root / "live.json",
                self.plan(),
                state="RUNNING",
            )


if __name__ == "__main__":
    unittest.main()
