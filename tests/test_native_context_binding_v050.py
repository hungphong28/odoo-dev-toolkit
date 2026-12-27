import copy
import json
import unittest

from unittest.mock import patch

from native_context_binding_v050 import (
    bind,
    verify_binding,
    runtime_identity,
    binding_fingerprint,
)

from native_approval_v050 import fingerprint

from test_native_context_adapter_v050 import (
    NativeContextAdapterTest,
)


class RuntimeBindingTest(unittest.TestCase):

    def setUp(self):

        self.fixture = NativeContextAdapterTest(
            "test_codex"
        )

        self.fixture.setUp()

        self.addCleanup(
            self.fixture.doCleanups
        )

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

    def check(self, binding, args, expected=None):

        return verify_binding(
            binding,
            expected or binding["scope_fingerprint"],
            *args,
        )

    def test_all_providers(self):

        for provider in (
            "codex",
            "claude",
            "antigravity",
        ):

            self.fixture.provider = provider

            args = self.args()
            binding = bind(*args)

            result = self.check(binding, args)

            self.assertTrue(
                result["binding_verified"]
            )

            self.assertEqual(
                result["provider"], provider
            )

    def test_offline_fingerprint_contract(self):

        binding = bind(*self.args())

        self.assertEqual(
            binding["scope_fingerprint"],
            binding_fingerprint(binding["scope"]),
        )

    def test_runtime_identity(self):

        binding = bind(*self.args())

        runtime = runtime_identity()

        self.assertEqual(
            binding["scope"]["runtime_files"],
            runtime,
        )

        self.assertEqual(
            binding["scope"]["runner_sha256"],
            runtime["native_runner_v050"],
        )

    def test_runtime_drift(self):

        args = self.args()
        binding = bind(*args)

        changed = runtime_identity()

        changed["native_runner_v050"] = "0" * 64

        with patch(
            "native_context_binding_v050.runtime_identity",
            return_value=changed,
        ):

            with self.assertRaisesRegex(
                ValueError,
                "RUNTIME_BINDING_DRIFT",
            ):
                self.check(binding, args)

    def test_provider_replay(self):

        args = self.args()
        binding = bind(*args)

        self.fixture.provider = "claude"

        with self.assertRaisesRegex(
            ValueError,
            "RUNTIME_BINDING_DRIFT",
        ):
            self.check(binding, self.args())

    def test_task_request_replay(self):

        args = self.args()
        binding = bind(*args)

        self.fixture.task_text = "Different task."

        with self.assertRaisesRegex(
            ValueError,
            "RUNTIME_BINDING_DRIFT",
        ):
            self.check(binding, self.args())

    def test_prompt_tampering(self):

        args = self.args()

        args[0]["prompt"] += " modified"

        with self.assertRaisesRegex(
            ValueError,
            "PREPARED_CONTEXT_MISMATCH",
        ):
            bind(*args)

    def test_binding_tampering(self):

        args = self.args()
        binding = bind(*args)

        expected = binding["scope_fingerprint"]

        binding["scope"]["commit"] = "0" * 40

        with self.assertRaisesRegex(
            ValueError,
            "RUNTIME_BINDING_MISMATCH",
        ):
            self.check(binding, args, expected)

    def test_forged_authority(self):

        args = self.args()
        binding = bind(*args)

        binding["scope"][
            "execution_authorized"
        ] = True

        binding["scope_fingerprint"] = binding_fingerprint(
            binding["scope"]
        )

        with self.assertRaisesRegex(
            ValueError,
            "RUNTIME_BINDING_DRIFT",
        ):
            self.check(binding, args)

    def test_no_authority(self):

        args = self.args()
        binding = bind(*args)

        result = self.check(binding, args)

        for flag in (
            "approval_reserved",
            "execution_authorized",
            "external_transfer_authorized",
            "provider_invoked",
        ):
            self.assertFalse(result[flag])

    def test_no_source_in_binding(self):

        binding = bind(*self.args())

        serialized = json.dumps(binding)

        self.assertNotIn(
            "return 42", serialized
        )

        self.assertNotIn(
            self.fixture.task_text,
            serialized,
        )

    def test_roundtrip(self):

        args = self.args()

        binding = bind(*args)

        restored = json.loads(
            json.dumps(binding)
        )

        self.assertTrue(
            self.check(restored, args)[
                "binding_verified"
            ]
        )

    def test_deterministic_binding(self):

        args = self.args()

        self.assertEqual(
            bind(*args),
            bind(*args),
        )



    def test_offline_scope_rejected_by_approval(self):

        binding = bind(*self.args())

        with self.assertRaisesRegex(
            ValueError, "scope"
        ):
            fingerprint(binding["scope"])

    def test_existing_approval_contract_unchanged(self):

        scope = {
            "task": "fixture",
            "provider": "codex",
            "bundle_sha256": "a" * 64,
            "runner_sha256": "b" * 64,
            "mode": "INLINE_READ_ONLY",
        }

        self.assertEqual(
            len(fingerprint(scope)), 64
        )

        with self.assertRaisesRegex(
            ValueError, "INVALID_OFFLINE_SCOPE"
        ):
            binding_fingerprint(scope)

    def test_extended_scope_fingerprint_coverage(self):

        binding = bind(*self.args())

        original = binding["scope_fingerprint"]

        for key in (
            "project",
            "commit",
            "bundle_sha256",
            "context_scope_sha256",
            "context_sha256",
            "graph_sha256",
            "prompt_sha256",
            "runner_sha256",
        ):

            changed = copy.deepcopy(
                binding["scope"]
            )

            changed[key] = "changed"

            self.assertNotEqual(
                binding_fingerprint(changed),
                original,
            )

    def test_runtime_files_fingerprint_coverage(self):

        binding = bind(*self.args())

        changed = copy.deepcopy(
            binding["scope"]
        )

        changed["runtime_files"][
            "native_dispatch_v050"
        ] = "0" * 64

        self.assertNotEqual(
            binding_fingerprint(changed),
            binding["scope_fingerprint"],
        )


if __name__ == "__main__":
    unittest.main()
