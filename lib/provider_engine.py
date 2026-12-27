"""Provider discovery and conservative failover policy.

This module does not launch coding agents, authenticate,
rotate accounts or authorize external side effects.
"""

import argparse
import json
import shutil
from dataclasses import dataclass

from task_continuity import TaskStore


PROVIDERS = ("codex", "claude", "gemini", "antigravity")

MAX_RETRIES = 3

ERROR_CLASSES = {
    "success",
    "confirmed_quota",
    "transient_rate_limit",
    "provider_unavailable",
    "context_limit",
    "authentication",
    "permission",
    "approval_required",
    "invalid_request",
    "qa_failure",
    "unknown",
}

# Internal normalized event contract.
# Native provider events must be mapped by verified adapters.
EVENT_CODES = {
    "quota_exhausted": "confirmed_quota",
    "rate_limited": "transient_rate_limit",
    "service_unavailable": "provider_unavailable",
    "context_exhausted": "context_limit",
    "authentication_failed": "authentication",
    "permission_denied": "permission",
    "approval_required": "approval_required",
    "invalid_request": "invalid_request",
    "qa_failed": "qa_failure",
}


def discover():
    result = {}

    for provider in PROVIDERS:
        path = shutil.which("agy" if provider == "antigravity" else provider)

        result[provider] = {
            "installed": bool(path),
            "executable": path,
            "version_verified": False,
            "authentication_verified": False,
            "adapter_verified": False,
            "execution_authorized": False,
        }

    return result


def classify(event):
    """Classify normalized structured events only.

    Free-text output is not authoritative evidence of quota.
    """

    if not isinstance(event, dict):
        raise ValueError("Invalid event")

    provider = event.get("provider")

    if provider not in PROVIDERS:
        raise ValueError("Unknown provider")

    exit_code = event.get("exit_code")

    if type(exit_code) is not int:
        raise ValueError("Invalid exit code")

    if not 0 <= exit_code <= 255:
        raise ValueError("Invalid exit code")

    if event.get("source") != "verified_adapter":
        return "unknown"

    code = event.get("code")

    if code == "completed" and exit_code == 0:
        return "success"

    if exit_code == 0:
        return "unknown"

    return EVENT_CODES.get(code, "unknown")


@dataclass(frozen=True)
class ProviderStatus:
    installed: bool = False
    authenticated: bool = False
    adapter_verified: bool = False
    quota_available: bool = False
    approved: bool = False
    paid_api: bool = False

    def eligible(self):
        return (
            self.installed
            and self.authenticated
            and self.adapter_verified
            and self.quota_available
            and self.approved
            and not self.paid_api
        )


def decide(
    current,
    error_class,
    statuses,
    retries=0,
    execution_state="unknown",
    effects_reconciled=False,
    approval_pending=False,
):
    if current not in PROVIDERS:
        raise ValueError("Unknown current provider")

    if error_class not in ERROR_CLASSES:
        raise ValueError("Unknown error class")

    if type(retries) is not int or retries < 0:
        raise ValueError("Invalid retry count")

    if execution_state not in {
        "running",
        "exited",
        "unknown",
    }:
        raise ValueError("Invalid execution state")

    for name, status in statuses.items():
        if name not in PROVIDERS:
            raise ValueError("Unknown provider status")

        if not isinstance(status, ProviderStatus):
            raise ValueError("Invalid provider status")

    def result(action, reason, target=None, delay=None):
        return {
            "action": action,
            "reason": reason,
            "current": current,
            "target": target,
            "retry_delay_seconds": delay,
            "execution_authorized": False,
            "approval_inherited": False,
        }

    if approval_pending:
        return result(
            "WAIT_APPROVAL",
            "Pending human approval",
        )

    if execution_state != "exited":
        return result(
            "RECONCILE",
            "Previous execution not confirmed exited",
        )

    if not effects_reconciled:
        return result(
            "RECONCILE",
            "Previous side effects not reconciled",
        )

    if error_class == "success":
        return result(
            "VERIFY",
            "Execution success requires acceptance evidence",
        )

    if error_class == "approval_required":
        return result(
            "WAIT_APPROVAL",
            "Human approval required",
        )

    if error_class in {
        "permission",
        "authentication",
        "invalid_request",
        "unknown",
    }:
        return result(
            "STOP",
            "Manual investigation required",
        )

    if error_class == "qa_failure":
        return result(
            "DEBUG",
            "QA failure is not provider exhaustion",
        )

    if error_class == "context_limit":
        return result(
            "COMPACT_OR_RESUME",
            "Preserve current provider and task state",
            target=current,
        )

    if error_class == "transient_rate_limit":
        if retries >= MAX_RETRIES:
            return result(
                "WAIT",
                "Transient retry budget exhausted",
            )

        return result(
            "RETRY",
            "Bounded retry on current provider",
            target=current,
            delay=min(120, 15 * (2 ** retries)),
        )

    if error_class == "provider_unavailable":
        if retries < MAX_RETRIES:
            return result(
                "RETRY",
                "Bounded retry before outage failover",
                target=current,
                delay=min(120, 15 * (2 ** retries)),
            )

    if error_class in {
        "confirmed_quota",
        "provider_unavailable",
    }:
        for provider in PROVIDERS:
            if provider == current:
                continue

            status = statuses.get(provider)

            if status and status.eligible():
                return result(
                    "PROPOSE_HANDOFF",
                    error_class,
                    target=provider,
                )

        return result(
            "WAIT",
            "No eligible approved provider",
        )

    return result(
        "STOP",
        "Unhandled condition",
    )


def handoff_state(
    store,
    current,
    error_class,
    statuses,
    retries,
    execution_state,
    effects_reconciled,
    approval_pending=False,
):
    """State-only handoff; never starts an agent."""

    decision = decide(
        current=current,
        error_class=error_class,
        statuses=statuses,
        retries=retries,
        execution_state=execution_state,
        effects_reconciled=effects_reconciled,
        approval_pending=approval_pending,
    )

    if decision["action"] != "PROPOSE_HANDOFF":
        return {"decision": decision, "handoff": None}

    state = store.read()

    if state["provider"] != current:
        raise RuntimeError("Provider state mismatch")

    handoff = store.handoff(
        decision["target"],
        error_class,
    )

    return {
        "decision": decision,
        "handoff": handoff,
    }


def main():
    parser = argparse.ArgumentParser()

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    commands.add_parser("discover")

    event = commands.add_parser("classify")
    event.add_argument("event_json")

    args = parser.parse_args()

    if args.command == "discover":
        result = discover()
    else:
        result = {
            "classification": classify(
                json.loads(args.event_json)
            ),
            "execution_authorized": False,
        }

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=False,
    ))


if __name__ == "__main__":
    main()
