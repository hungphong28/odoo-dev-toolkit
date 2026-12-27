import copy
import json
import unittest

from native_context_adapter_v050 import (
    prepare,
    verify,
    audit_metadata,
)

from secure_context_bundle import (
    prepare as prepare_bundle,
    context_digest,
)

from test_context_snapshot import ContextSnapshotTest


class NativeContextAdapterTest(unittest.TestCase):

    def setUp(self):

        self.project = "DEMO_PROJECT"
        self.task = "delivery-cancel"
        self.commit = "a" * 40
        self.provider = "codex"

        self.task_text = "Review cancellation logic."

        record = {
            "path": "fixture/models.py",
            "sha256": "b" * 64,
            "start_line": 1,
            "end_line": 2,
            "source": "def target():\n    return 42",
        }

        pages = [{"records": [record]}]

        snapshot = {
            "snapshot_verified": True,
            "indexed_query_complete": True,
            "external_transfer_authorized": False,
            "commit": self.commit,
            "graph_sha256": "c" * 64,
            "context_sha256": context_digest(pages),
            "source_hashes": {
                record["path"]: record["sha256"]
            },
            "context": {
                "complete": True,
                "source_verified": True,
                "index_exhausted": True,
                "external_transfer_authorized": False,
                "pages": pages,
            },
        }

        self.bundle = prepare_bundle(
            snapshot,
            self.project,
            self.task,
            ["fixture"],
        )

    def args(self):

        return (
            self.bundle,
            self.provider,
            self.project,
            self.task,
            self.commit,
            self.bundle["bundle_sha256"],
        )

    def make(self, budget=524288):

        return prepare(
            *self.args(),
            self.task_text,
            max_prompt_bytes=budget,
        )

    def check(self, prepared, fingerprint=None):

        return verify(
            prepared,
            *self.args(),
            fingerprint or prepared["scope_sha256"],
            self.task_text,
        )

    def test_codex(self):

        result = self.check(self.make())

        self.assertEqual(result["provider"], "codex")
        self.assertTrue(
            result["prepared_context_verified"]
        )

    def test_claude(self):

        self.provider = "claude"

        self.assertEqual(
            self.check(self.make())["provider"],
            "claude",
        )

    def test_antigravity(self):

        self.provider = "antigravity"

        self.assertEqual(
            self.check(self.make())["provider"],
            "antigravity",
        )

    def test_unsupported_provider(self):

        self.provider = "unknown"

        with self.assertRaisesRegex(
            ValueError, "UNSUPPORTED_PROVIDER"
        ):
            self.make()

    def test_provider_replay(self):

        prepared = self.make()

        self.provider = "claude"

        with self.assertRaisesRegex(
            ValueError, "EXPECTED_SCOPE_MISMATCH"
        ):
            self.check(prepared)

    def test_task_replay(self):

        prepared = self.make()

        self.task_text = "Different task request."

        with self.assertRaisesRegex(
            ValueError, "EXPECTED_SCOPE_MISMATCH"
        ):
            self.check(prepared)

    def test_prompt_tampering(self):

        prepared = self.make()

        prepared["prompt"] += " modified"

        with self.assertRaisesRegex(
            ValueError, "PREPARED_CONTEXT_MISMATCH"
        ):
            self.check(prepared)

    def test_scope_tampering(self):

        prepared = self.make()

        prepared["scope"][
            "execution_authorized"
        ] = True

        with self.assertRaisesRegex(
            ValueError, "PREPARED_CONTEXT_MISMATCH"
        ):
            self.check(prepared)

    def test_bundle_tampering(self):

        self.bundle["body"]["pages"][0][
            "records"
        ][0]["source"] = "modified"

        with self.assertRaisesRegex(
            ValueError, "BUNDLE_FINGERPRINT_MISMATCH"
        ):
            self.make()

    def test_prompt_budget(self):

        self.task_text = "x" * 4096

        with self.assertRaisesRegex(
            ValueError, "PROMPT_BUDGET_EXCEEDED"
        ):
            self.make(budget=1024)

    def test_sensitive_task_text(self):

        secret = "synthetic-password-value"

        self.task_text = (
            'password = "' + secret + '"'
        )

        with self.assertRaises(ValueError) as error:
            self.make()

        self.assertIn(
            "SENSITIVE_TASK_TEXT",
            str(error.exception),
        )

        self.assertNotIn(
            secret, str(error.exception)
        )

    def test_empty_task_text(self):

        self.task_text = " "

        with self.assertRaisesRegex(
            ValueError, "INVALID_TASK_TEXT"
        ):
            self.make()

    def test_json_roundtrip(self):

        prepared = self.make()

        restored = json.loads(
            json.dumps(
                prepared,
                ensure_ascii=False,
            )
        )

        self.assertTrue(
            self.check(restored)[
                "prepared_context_verified"
            ]
        )

    def test_source_order_preserved(self):

        prepared = self.make()

        document = json.loads(prepared["prompt"])

        expected = self.bundle["body"]["pages"]

        self.assertEqual(
            document["source_context"],
            expected,
        )

        self.assertEqual(
            list(document["source_context"][0]["records"][0]),
            list(expected[0]["records"][0]),
        )

    def test_metadata_no_source(self):

        metadata = audit_metadata(self.make())

        serialized = json.dumps(metadata)

        self.assertNotIn("return 42", serialized)
        self.assertNotIn(self.task_text, serialized)
        self.assertNotIn("prompt", metadata)
        self.assertNotIn("pages", metadata)

    def test_no_authority(self):

        result = self.check(self.make())

        self.assertFalse(
            result["execution_authorized"]
        )

        self.assertFalse(
            result["external_transfer_authorized"]
        )

        self.assertFalse(result["provider_invoked"])

    def test_deterministic_preparation(self):

        self.assertEqual(
            self.make(),
            self.make(),
        )

    def test_real_snapshot_pipeline(self):

        fixture = ContextSnapshotTest(
            "test_verified_snapshot"
        )

        try:

            fixture.setUp()

            from secure_context_bundle import (
                retrieve_and_prepare
            )

            self.commit = fixture.commit

            self.bundle = retrieve_and_prepare(
                fixture.root,
                fixture.db,
                fixture.commit,
                ["target_method"],
                self.project,
                self.task,
                ["fixture"],
            )

            for provider in (
                "codex",
                "claude",
                "antigravity",
            ):

                self.provider = provider

                result = self.check(self.make())

                self.assertTrue(
                    result["prepared_context_verified"]
                )

                self.assertFalse(
                    result["provider_invoked"]
                )

        finally:
            fixture.doCleanups()


if __name__ == "__main__":
    unittest.main()
