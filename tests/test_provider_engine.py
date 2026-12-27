import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from provider_engine import (
    ProviderStatus,
    classify,
    decide,
    discover,
    handoff_state,
)

from task_continuity import TaskStore, hash_value


class ProviderEngineTest(unittest.TestCase):

    def setUp(self):
        self.ready = ProviderStatus(
            installed=True,
            authenticated=True,
            adapter_verified=True,
            quota_available=True,
            approved=True,
        )

        self.statuses = {
            "codex": self.ready,
            "claude": self.ready,
            "gemini": self.ready,
        }

    def decision(self, error, **kwargs):
        options = {
            "current": "codex",
            "error_class": error,
            "statuses": self.statuses,
            "execution_state": "exited",
            "effects_reconciled": True,
        }

        options.update(kwargs)

        return decide(**options)

    def test_discovery_no_execution(self):
        with patch(
            "provider_engine.shutil.which",
            return_value="/usr/bin/example",
        ):
            result = discover()

        self.assertTrue(result["codex"]["installed"])
        self.assertFalse(
            result["codex"]["authentication_verified"]
        )
        self.assertFalse(
            result["codex"]["execution_authorized"]
        )

    def test_discovery_missing(self):
        with patch(
            "provider_engine.shutil.which",
            return_value=None,
        ):
            result = discover()

        self.assertFalse(result["gemini"]["installed"])

    def test_confirmed_quota_classification(self):
        result = classify({
            "provider": "codex",
            "source": "verified_adapter",
            "exit_code": 1,
            "code": "quota_exhausted",
        })

        self.assertEqual(result, "confirmed_quota")

    def test_untrusted_event(self):
        result = classify({
            "provider": "codex",
            "source": "terminal_text",
            "exit_code": 1,
            "code": "quota_exhausted",
        })

        self.assertEqual(result, "unknown")

    def test_unknown_event(self):
        result = classify({
            "provider": "claude",
            "source": "verified_adapter",
            "exit_code": 1,
            "code": "unexpected",
        })

        self.assertEqual(result, "unknown")

    def test_success_classification(self):
        result = classify({
            "provider": "gemini",
            "source": "verified_adapter",
            "exit_code": 0,
            "code": "completed",
        })

        self.assertEqual(result, "success")

    def test_contradictory_event(self):
        result = classify({
            "provider": "codex",
            "source": "verified_adapter",
            "exit_code": 0,
            "code": "quota_exhausted",
        })

        self.assertEqual(result, "unknown")

    def test_quota_handoff(self):
        result = self.decision("confirmed_quota")

        self.assertEqual(
            result["action"],
            "PROPOSE_HANDOFF",
        )
        self.assertEqual(result["target"], "claude")

    def test_skip_unavailable_provider(self):
        self.statuses["claude"] = ProviderStatus()

        result = self.decision("confirmed_quota")

        self.assertEqual(result["target"], "gemini")

    def test_no_provider_available(self):
        self.statuses["claude"] = ProviderStatus()
        self.statuses["gemini"] = ProviderStatus()

        self.assertEqual(
            self.decision("confirmed_quota")["action"],
            "WAIT",
        )

    def test_paid_api_not_selected(self):
        self.statuses["claude"] = ProviderStatus(
            installed=True,
            authenticated=True,
            adapter_verified=True,
            quota_available=True,
            approved=True,
            paid_api=True,
        )

        self.assertEqual(
            self.decision("confirmed_quota")["target"],
            "gemini",
        )

    def test_unapproved_provider_not_selected(self):
        self.statuses["claude"] = ProviderStatus(
            installed=True,
            authenticated=True,
            adapter_verified=True,
            quota_available=True,
        )

        self.assertEqual(
            self.decision("confirmed_quota")["target"],
            "gemini",
        )

    def test_transient_retry(self):
        result = self.decision(
            "transient_rate_limit",
            retries=1,
        )

        self.assertEqual(result["action"], "RETRY")
        self.assertEqual(result["target"], "codex")
        self.assertEqual(
            result["retry_delay_seconds"], 30
        )

    def test_transient_retry_exhausted(self):
        result = self.decision(
            "transient_rate_limit",
            retries=3,
        )

        self.assertEqual(result["action"], "WAIT")

    def test_outage_retry(self):
        result = self.decision(
            "provider_unavailable",
            retries=0,
        )

        self.assertEqual(result["action"], "RETRY")

    def test_outage_failover(self):
        result = self.decision(
            "provider_unavailable",
            retries=3,
        )

        self.assertEqual(
            result["action"],
            "PROPOSE_HANDOFF",
        )

    def test_context_limit(self):
        self.assertEqual(
            self.decision("context_limit")["action"],
            "COMPACT_OR_RESUME",
        )

    def test_qa_failure_no_failover(self):
        self.assertEqual(
            self.decision("qa_failure")["action"],
            "DEBUG",
        )

    def test_authentication_no_failover(self):
        self.assertEqual(
            self.decision("authentication")["action"],
            "STOP",
        )

    def test_permission_no_failover(self):
        self.assertEqual(
            self.decision("permission")["action"],
            "STOP",
        )

    def test_invalid_request_no_failover(self):
        self.assertEqual(
            self.decision("invalid_request")["action"],
            "STOP",
        )

    def test_unknown_error_no_failover(self):
        self.assertEqual(
            self.decision("unknown")["action"],
            "STOP",
        )

    def test_pending_approval(self):
        result = self.decision(
            "confirmed_quota",
            approval_pending=True,
        )

        self.assertEqual(
            result["action"],
            "WAIT_APPROVAL",
        )

    def test_running_execution(self):
        result = self.decision(
            "confirmed_quota",
            execution_state="running",
        )

        self.assertEqual(
            result["action"],
            "RECONCILE",
        )

    def test_unknown_execution(self):
        result = self.decision(
            "confirmed_quota",
            execution_state="unknown",
        )

        self.assertEqual(
            result["action"],
            "RECONCILE",
        )

    def test_unreconciled_side_effects(self):
        result = self.decision(
            "confirmed_quota",
            effects_reconciled=False,
        )

        self.assertEqual(
            result["action"],
            "RECONCILE",
        )

    def test_success_requires_verification(self):
        self.assertEqual(
            self.decision("success")["action"],
            "VERIFY",
        )

    def test_no_automatic_authorization(self):
        result = self.decision("confirmed_quota")

        self.assertFalse(
            result["execution_authorized"]
        )

        self.assertFalse(
            result["approval_inherited"]
        )

    def test_state_handoff_integration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = TaskStore(root / "state")
            fp = hash_value("fixture")

            store.initialize(
                "max",
                "fixture",
                fp,
                fp,
                "codex",
            )

            evidence = root / "safety.log"
            evidence.write_text("SAFETY=PASS\n")

            store.record_gate(
                "safety", "PASS", 0,
                evidence, fp,
            )

            result = handoff_state(
                store=store,
                current="codex",
                error_class="confirmed_quota",
                statuses=self.statuses,
                retries=0,
                execution_state="exited",
                effects_reconciled=True,
            )

            self.assertEqual(
                result["handoff"]["provider"],
                "claude",
            )

            self.assertEqual(
                result["handoff"]["verified_gates"],
                ["safety"],
            )

            self.assertEqual(
                result["handoff"]["next_gate"],
                "source",
            )

            self.assertFalse(
                result["handoff"]
                ["execution_authorized"]
            )

    def test_blocked_handoff_preserves_state(self):
        with tempfile.TemporaryDirectory() as temp:
            store = TaskStore(
                Path(temp) / "state"
            )

            fp = hash_value("fixture")

            store.initialize(
                "max", "fixture", fp, fp, "codex"
            )

            result = handoff_state(
                store=store,
                current="codex",
                error_class="confirmed_quota",
                statuses=self.statuses,
                retries=0,
                execution_state="running",
                effects_reconciled=False,
            )

            self.assertIsNone(result["handoff"])

            self.assertEqual(
                store.read()["provider"],
                "codex",
            )


if __name__ == "__main__":
    unittest.main()
