import copy
import json
import os
import pathlib
import tempfile
import unittest

from native_execution_v050 import (
    ExecutionLedger,
    decide_continuation,
    import_codex_evidence,
    parse_usage,
)

LIVE = pathlib.Path(os.environ["MAX_LIVE_EVIDENCE"])


class NativeExecutionTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        self.path = self.root / "ledger.sqlite3"
        self.ledger = ExecutionLedger(self.path)
        self.record = import_codex_evidence(LIVE)

    def tearDown(self):
        self.ledger.close()
        self.temp.cleanup()

    def test_real_native_import(self):
        self.assertEqual(
            self.record["execution_kind"], "LIVE"
        )
        self.assertEqual(
            self.record["usage"]["input_tokens"], 48265
        )
        self.assertEqual(
            self.record["usage"]["output_tokens"], 154
        )

    def test_real_cache_accounting(self):
        usage = self.record["usage"]

        self.assertEqual(
            usage["cached_input_tokens"], 45317
        )
        self.assertEqual(
            usage["uncached_input_tokens"], 2948
        )
        self.assertEqual(
            usage["total_tokens"], 48419
        )

    def test_duplicate_execution(self):
        self.assertEqual(
            self.ledger.ingest(self.record), "IMPORTED"
        )
        self.assertEqual(
            self.ledger.ingest(self.record), "REUSED"
        )
        self.assertEqual(
            self.ledger.totals()["execution_count"], 1
        )

    def test_conflicting_execution(self):
        self.ledger.ingest(self.record)

        changed = copy.deepcopy(self.record)
        changed["status"] = "FAILED"

        with self.assertRaises(ValueError):
            self.ledger.ingest(changed)

    def test_persistent_restart(self):
        self.ledger.ingest(self.record)

        self.ledger.close()
        self.ledger = ExecutionLedger(self.path)

        self.assertEqual(
            self.ledger.ingest(self.record), "REUSED"
        )
        self.assertEqual(
            self.ledger.totals()["total_tokens"], 48419
        )

    def test_checkpoint_resume(self):
        revision = self.ledger.checkpoint(
            "P0615", 0, {
                "last_pass": "P06145",
                "execution_id": self.record["execution_id"],
            }
        )

        self.assertEqual(revision, 1)

        self.ledger.close()
        self.ledger = ExecutionLedger(self.path)

        self.assertEqual(
            self.ledger.latest("P0615")["revision"], 1
        )

    def test_stale_checkpoint(self):
        self.ledger.checkpoint("P0615", 0, {})

        with self.assertRaises(ValueError):
            self.ledger.checkpoint("P0615", 0, {})

    def test_checkpoint_revision(self):
        self.ledger.checkpoint("P0615", 0, {})
        self.ledger.checkpoint("P0615", 1, {
            "status": "READY"
        })

        self.assertEqual(
            self.ledger.latest("P0615")["revision"], 2
        )

    def test_unknown_cache_not_fabricated(self):
        usage = parse_usage({
            "input_tokens": 100,
            "output_tokens": 10,
        })

        self.assertIsNone(
            usage["cached_input_tokens"]
        )
        self.assertIsNone(
            usage["uncached_input_tokens"]
        )

    def test_invalid_cache(self):
        with self.assertRaises(ValueError):
            parse_usage({
                "input_tokens": 10,
                "output_tokens": 1,
                "cached_input_tokens": 11,
            })

    def test_negative_usage(self):
        with self.assertRaises(ValueError):
            parse_usage({
                "input_tokens": -1,
                "output_tokens": 1,
            })

    def test_boolean_usage(self):
        with self.assertRaises(ValueError):
            parse_usage({
                "input_tokens": True,
                "output_tokens": 1,
            })

    def test_synthetic_excluded_from_totals(self):
        record = copy.deepcopy(self.record)
        record["execution_kind"] = "SYNTHETIC"
        record["execution_id"] = "fixture-only"

        self.ledger.ingest(record)

        self.assertEqual(
            self.ledger.totals()["execution_count"], 0
        )

    def test_corrupted_summary(self):
        for name in (
            "execution-summary.json",
            "events.jsonl",
        ):
            (self.root / name).write_bytes(
                (LIVE / name).read_bytes()
            )

        path = self.root / "execution-summary.json"
        summary = json.loads(path.read_text())
        summary["usage"]["input_tokens"] += 1
        path.write_text(json.dumps(summary))

        with self.assertRaises(ValueError):
            import_codex_evidence(self.root)


class ContinuationTests(unittest.TestCase):

    def setUp(self):
        self.ready = {
            "authenticated": True,
            "live_verified": True,
            "execution_authorized": True,
            "scope_compatible": True,
            "available": True,
            "billing_mode": "SUBSCRIPTION",
        }

    def decide(self, failure, states=None, **kwargs):
        kwargs.setdefault("checkpoint_verified", True)

        return decide_continuation(
            "codex",
            failure,
            states or {},
            **kwargs,
        )["action"]

    def test_success(self):
        self.assertEqual(
            self.decide("SUCCESS"),
            "CONTINUE_NEXT_GATE",
        )

    def test_active_job(self):
        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA", active_job=True
            ),
            "WAIT_ACTIVE_JOB",
        )

    def test_uncertain_side_effects(self):
        self.assertEqual(
            self.decide(
                "PROVIDER_UNAVAILABLE",
                side_effects_uncertain=True,
            ),
            "RECONCILE_SIDE_EFFECTS",
        )

    def test_pending_approval(self):
        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                pending_approval=True,
            ),
            "WAIT_APPROVAL",
        )

    def test_security_stop(self):
        self.assertEqual(
            self.decide("SECURITY_DENIED"),
            "STOP_SECURITY",
        )

    def test_qa_failure(self):
        self.assertEqual(
            self.decide("QA_FAILED"),
            "DEBUG_CURRENT_TASK",
        )

    def test_auth_required(self):
        self.assertEqual(
            self.decide("AUTH_REQUIRED"),
            "WAIT_AUTHENTICATION",
        )

    def test_context_limit(self):
        self.assertEqual(
            self.decide("CONTEXT_LIMIT"),
            "COMPACT_OR_NEW_SESSION",
        )

    def test_checkpoint_required(self):
        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                checkpoint_verified=False,
            ),
            "CREATE_CHECKPOINT",
        )

    def test_transient_retry(self):
        self.assertEqual(
            self.decide("TRANSIENT_ERROR"),
            "RETRY_CURRENT_PROVIDER",
        )

    def test_retry_exhausted(self):
        self.assertEqual(
            self.decide(
                "TRANSIENT_ERROR",
                {"claude": self.ready},
                retry_count=2,
            ),
            "FAILOVER_PROVIDER",
        )

    def test_confirmed_quota_failover(self):
        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                {"claude": self.ready},
            ),
            "FAILOVER_PROVIDER",
        )

    def test_no_authenticated_provider(self):
        self.assertEqual(
            self.decide("CONFIRMED_QUOTA"),
            "WAIT_PROVIDER_AVAILABLE",
        )

    def test_paid_api_not_selected(self):
        state = dict(self.ready)
        state["billing_mode"] = "PAID_API"

        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                {"claude": state},
            ),
            "WAIT_PROVIDER_AVAILABLE",
        )

    def test_unapproved_provider(self):
        state = dict(self.ready)
        state["execution_authorized"] = False

        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                {"claude": state},
            ),
            "WAIT_PROVIDER_AVAILABLE",
        )

    def test_unverified_provider(self):
        state = dict(self.ready)
        state["live_verified"] = False

        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                {"claude": state},
            ),
            "WAIT_PROVIDER_AVAILABLE",
        )

    def test_incompatible_scope(self):
        state = dict(self.ready)
        state["scope_compatible"] = False

        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                {"claude": state},
            ),
            "WAIT_PROVIDER_AVAILABLE",
        )

    def test_attempted_provider_not_repeated(self):
        self.assertEqual(
            self.decide(
                "CONFIRMED_QUOTA",
                {"claude": self.ready},
                attempted=("claude",),
            ),
            "WAIT_PROVIDER_AVAILABLE",
        )

    def test_unknown_error_stops(self):
        self.assertEqual(
            self.decide("UNKNOWN"),
            "STOP_UNCLASSIFIED_ERROR",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
