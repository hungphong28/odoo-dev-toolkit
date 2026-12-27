import copy
import unittest

from secure_context_bundle import (
    prepare,
    verify,
    digest,
    context_digest,
)

from test_context_snapshot import ContextSnapshotTest


class SecureContextBundleTest(unittest.TestCase):

    def setUp(self):

        self.project = "DEMO_PROJECT"
        self.task = "delivery-cancel"
        self.commit = "a" * 40
        self.path = "fixture/models.py"
        self.scope = ["fixture"]

        self.record = {
            "path": self.path,
            "sha256": "b" * 64,
            "start_line": 1,
            "end_line": 2,
            "source": "def target():\n    return 42",
        }

    def snapshot(self):

        pages = [{
            "records": [copy.deepcopy(self.record)]
        }]

        return {
            "snapshot_verified": True,
            "indexed_query_complete": True,
            "external_transfer_authorized": False,
            "commit": self.commit,
            "graph_sha256": "c" * 64,
            "context_sha256": context_digest(pages),
            "source_hashes": {
                self.record["path"]:
                    self.record["sha256"]
            },
            "context": {
                "complete": True,
                "source_verified": True,
                "index_exhausted": True,
                "external_transfer_authorized": False,
                "pages": pages,
            },
        }

    def bundle(self, snapshot=None, budget=262144):

        return prepare(
            snapshot or self.snapshot(),
            self.project,
            self.task,
            self.scope,
            max_total_bytes=budget,
        )

    def verify_bundle(self, bundle, fingerprint=None):

        return verify(
            bundle,
            self.project,
            self.task,
            self.commit,
            fingerprint or bundle["bundle_sha256"],
        )

    def test_valid_bundle(self):

        result = self.verify_bundle(self.bundle())

        self.assertTrue(result["bundle_verified"])

    def test_deterministic_fingerprint(self):

        self.assertEqual(
            self.bundle()["bundle_sha256"],
            self.bundle()["bundle_sha256"],
        )

    def test_no_authority(self):

        result = self.verify_bundle(self.bundle())

        self.assertFalse(
            result["external_transfer_authorized"]
        )

        self.assertFalse(
            result["execution_authorized"]
        )

    def test_scope_denied(self):

        self.scope = ["another_addon"]

        with self.assertRaisesRegex(
            ValueError, "SOURCE_OUTSIDE_APPROVED_SCOPE"
        ):
            self.bundle()

    def test_path_traversal(self):

        self.record["path"] = "fixture/../secret.py"

        with self.assertRaisesRegex(
            ValueError, "INVALID_SOURCE_PATH"
        ):
            self.bundle()

    def test_sensitive_path(self):

        self.record["path"] = "fixture/.env"

        with self.assertRaisesRegex(
            ValueError, "SENSITIVE_PATH"
        ):
            self.bundle()

    def test_private_key(self):

        self.record["source"] = (
            "-----BEGIN PRIVATE KEY-----"
        )

        with self.assertRaisesRegex(
            ValueError, "PRIVATE_KEY"
        ):
            self.bundle()

    def test_credential_assignment(self):

        secret = "synthetic-test-secret"

        self.record["source"] = (
            'password = "' + secret + '"'
        )

        with self.assertRaises(ValueError) as error:
            self.bundle()

        self.assertIn(
            "CREDENTIAL_ASSIGNMENT",
            str(error.exception),
        )

        self.assertNotIn(
            secret, str(error.exception)
        )

    def test_credential_uri(self):

        self.record["source"] = (
            "postgresql://fixture:synthetic@localhost/db"
        )

        with self.assertRaisesRegex(
            ValueError, "CREDENTIAL_URI"
        ):
            self.bundle()

    def test_budget_exceeded(self):

        self.record["source"] = "x" * 2048

        with self.assertRaisesRegex(
            ValueError, "CONTEXT_BUDGET_EXCEEDED"
        ):
            self.bundle(budget=1024)

    def test_snapshot_tampering(self):

        snapshot = self.snapshot()

        snapshot["context"]["pages"][0][
            "records"
        ][0]["source"] = "modified"

        with self.assertRaisesRegex(
            ValueError, "CONTEXT_FINGERPRINT_MISMATCH"
        ):
            self.bundle(snapshot)

    def test_bundle_tampering(self):

        bundle = self.bundle()

        fingerprint = bundle["bundle_sha256"]

        bundle["body"]["task"] = "another-task"

        with self.assertRaisesRegex(
            ValueError, "BUNDLE_FINGERPRINT_MISMATCH"
        ):
            self.verify_bundle(bundle, fingerprint)

    def test_scope_replay(self):

        bundle = self.bundle()

        self.task = "another-task"

        with self.assertRaisesRegex(
            ValueError, "BUNDLE_SCOPE_MISMATCH"
        ):
            self.verify_bundle(bundle)

    def test_forged_authority(self):

        bundle = self.bundle()

        bundle["body"][
            "external_transfer_authorized"
        ] = True

        bundle["bundle_sha256"] = digest(
            bundle["body"]
        )

        with self.assertRaisesRegex(
            ValueError, "UNEXPECTED_BUNDLE_AUTHORITY"
        ):
            self.verify_bundle(bundle)

    def test_incomplete_snapshot(self):

        snapshot = self.snapshot()

        snapshot["indexed_query_complete"] = False

        with self.assertRaisesRegex(
            ValueError, "INCOMPLETE_CONTEXT"
        ):
            self.bundle(snapshot)

    def test_source_hash_mismatch(self):

        snapshot = self.snapshot()

        snapshot["source_hashes"][self.path] = (
            "d" * 64
        )

        with self.assertRaisesRegex(
            ValueError, "SOURCE_HASH_MISMATCH"
        ):
            self.bundle(snapshot)

    def test_detached_bundle(self):

        snapshot = self.snapshot()

        bundle = self.bundle(snapshot)

        snapshot["context"]["pages"].clear()

        self.assertTrue(
            self.verify_bundle(bundle)[
                "bundle_verified"
            ]
        )

    def test_real_snapshot_integration(self):

        fixture = ContextSnapshotTest(
            "test_verified_snapshot"
        )

        try:

            fixture.setUp()

            from secure_context_bundle import (
                retrieve_and_prepare
            )

            bundle = retrieve_and_prepare(
                fixture.root,
                fixture.db,
                fixture.commit,
                ["target_method"],
                self.project,
                self.task,
                ["fixture"],
            )

            result = verify(
                bundle,
                self.project,
                self.task,
                fixture.commit,
                bundle["bundle_sha256"],
            )

            self.assertTrue(
                result["bundle_verified"]
            )

        finally:
            fixture.doCleanups()



    def test_preserve_snapshot_key_order(self):

        snapshot = self.snapshot()

        original_pages = copy.deepcopy(
            snapshot["context"]["pages"]
        )

        bundle = self.bundle(snapshot)

        prepared_pages = bundle["body"]["pages"]

        self.assertEqual(
            list(original_pages[0]["records"][0]),
            list(prepared_pages[0]["records"][0]),
        )

        self.assertEqual(
            context_digest(prepared_pages),
            snapshot["context_sha256"],
        )

        self.assertTrue(
            self.verify_bundle(bundle)[
                "bundle_verified"
            ]
        )

    def test_bundle_json_roundtrip(self):

        import json

        bundle = self.bundle()

        fingerprint = bundle["bundle_sha256"]

        restored = json.loads(
            json.dumps(
                bundle,
                ensure_ascii=False,
            )
        )

        self.assertEqual(
            restored["bundle_sha256"],
            fingerprint,
        )

        self.assertTrue(
            self.verify_bundle(
                restored,
                fingerprint,
            )["bundle_verified"]
        )


if __name__ == "__main__":
    unittest.main()
