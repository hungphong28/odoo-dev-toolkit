"""Native execution evidence and continuity records.

No provider execution, authentication or network access.
"""

import hashlib
import json
import os
import pathlib
import re
import sqlite3
import time
import uuid

PROVIDERS = frozenset({
    "codex",
    "claude",
    "gemini", "antigravity",
})

MAX_EVIDENCE_BYTES = 16 * 1024 * 1024


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(
        canonical(value).encode("utf-8")
    ).hexdigest()


def read_evidence(root, name):
    root = pathlib.Path(root).resolve()

    if pathlib.Path(name).name != name:
        raise ValueError("Invalid evidence filename")

    path = root / name

    if path.is_symlink() or not path.is_file():
        raise ValueError("Invalid evidence file")

    if path.stat().st_size > MAX_EVIDENCE_BYTES:
        raise ValueError("Evidence exceeds size limit")

    return path.read_bytes()


def parse_usage(value):
    if not isinstance(value, dict):
        raise ValueError("Missing usage")

    result = {}

    for key in ("input_tokens", "output_tokens"):
        number = value.get(key)

        if type(number) is not int or number < 0:
            raise ValueError("Invalid token usage")

        result[key] = number

    cached = value.get("cached_input_tokens")

    if cached is not None:
        if type(cached) is not int:
            raise ValueError("Invalid cached tokens")

        if not 0 <= cached <= result["input_tokens"]:
            raise ValueError("Cached tokens exceed input")

    result["cached_input_tokens"] = cached

    result["uncached_input_tokens"] = (
        result["input_tokens"] - cached
        if cached is not None else None
    )

    result["total_tokens"] = (
        result["input_tokens"]
        + result["output_tokens"]
    )

    return result


def import_codex_evidence(root):
    """Import one verified Codex execution.

    The caller must verify the checkpoint manifest first.
    """

    summary_raw = read_evidence(
        root, "execution-summary.json"
    )

    events_raw = read_evidence(
        root, "events.jsonl"
    )

    summary = json.loads(summary_raw)

    if summary.get("provider") != "codex":
        raise ValueError("Unexpected provider")

    if summary.get("auth_mode") != "chatgpt":
        raise ValueError("Unexpected authentication mode")

    if summary.get("job_exit") != "0":
        raise ValueError("Execution did not succeed")

    for key in (
        "turn_completed",
        "model_response_verified",
        "usage_verified",
        "authentication_verified",
        "https_transport_verified",
        "gateway_verified",
    ):
        if summary.get(key) is not True:
            raise ValueError("Missing gate: " + key)

    if summary.get("turn_failed") is not False:
        raise ValueError("Failed turn")

    events = [
        json.loads(line)
        for line in events_raw.splitlines()
        if line.strip()
    ]

    threads = [
        event for event in events
        if event.get("type") == "thread.started"
    ]

    turns = [
        event for event in events
        if event.get("type") == "turn.completed"
    ]

    if len(threads) != 1 or len(turns) != 1:
        raise ValueError("Unexpected execution cardinality")

    if any(
        event.get("type") == "turn.failed"
        for event in events
    ):
        raise ValueError("Failed native event")

    session = threads[0].get("thread_id")

    if not isinstance(session, str):
        raise ValueError("Missing native session")

    uuid.UUID(session)

    if session != summary.get("session_id"):
        raise ValueError("Session mismatch")

    usage = parse_usage(turns[0].get("usage"))

    if usage != parse_usage(summary.get("usage")):
        raise ValueError("Usage mismatch")

    if usage["output_tokens"] == 0:
        raise ValueError("No model output")

    if len(events) != summary.get("jsonl_event_count"):
        raise ValueError("Event count mismatch")

    evidence_hash = hashlib.sha256(
        events_raw
    ).hexdigest()

    record = {
        "schema_version": 1,
        "provider": "codex",
        "auth_mode": "chatgpt",
        "execution_kind": "LIVE",
        "status": "SUCCEEDED",
        "session_id": session,
        "event_count": len(events),
        "usage": usage,
        "events_sha256": evidence_hash,
        "summary_sha256": hashlib.sha256(
            summary_raw
        ).hexdigest(),
        "workspace_kind": "SYNTHETIC",
        "workspace_write": False,
        "api_key_mode": False,
    }

    record["execution_id"] = digest({
        "provider": record["provider"],
        "session_id": session,
        "events_sha256": evidence_hash,
    })

    return record


class ExecutionLedger:
    """SQLite single-writer transactions and deduplication."""

    def __init__(self, path):
        path = pathlib.Path(path)

        if path.is_symlink():
            raise ValueError("Symlink ledger rejected")

        self.db = sqlite3.connect(
            path,
            timeout=10,
            isolation_level=None,
        )

        os.chmod(path, 0o600)

        self.db.execute("PRAGMA journal_mode=DELETE")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")

        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS executions (
                execution_id TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                session_id TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS checkpoints (
                task_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                payload TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY(task_id, revision)
            );
        """)

    def close(self):
        self.db.close()

    def ingest(self, record):
        payload = canonical(record)
        execution_id = record["execution_id"]

        self.db.execute("BEGIN IMMEDIATE")

        try:
            row = self.db.execute(
                """SELECT payload FROM executions
                   WHERE execution_id = ?""",
                (execution_id,),
            ).fetchone()

            if row is not None:
                if row[0] != payload:
                    raise ValueError(
                        "Execution identity conflict"
                    )

                self.db.execute("COMMIT")
                return "REUSED"

            self.db.execute(
                """INSERT INTO executions
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    execution_id,
                    record["provider"],
                    record["session_id"],
                    payload,
                    int(time.time()),
                ),
            )

            self.db.execute("COMMIT")
            return "IMPORTED"

        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def checkpoint(self, task_id, expected_revision, state):
        if not re.fullmatch(
            r"[A-Za-z0-9_.-]{1,128}", task_id
        ):
            raise ValueError("Invalid task identity")

        self.db.execute("BEGIN IMMEDIATE")

        try:
            row = self.db.execute(
                """SELECT MAX(revision)
                   FROM checkpoints
                   WHERE task_id = ?""",
                (task_id,),
            ).fetchone()

            current = row[0] or 0

            if current != expected_revision:
                raise ValueError(
                    "Checkpoint revision conflict"
                )

            revision = current + 1

            self.db.execute(
                """INSERT INTO checkpoints
                   VALUES (?, ?, ?, ?)""",
                (
                    task_id,
                    revision,
                    canonical(state),
                    int(time.time()),
                ),
            )

            self.db.execute("COMMIT")
            return revision

        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def latest(self, task_id):
        row = self.db.execute(
            """SELECT revision, payload
               FROM checkpoints
               WHERE task_id = ?
               ORDER BY revision DESC LIMIT 1""",
            (task_id,),
        ).fetchone()

        if row is None:
            return None

        return {
            "revision": row[0],
            "state": json.loads(row[1]),
        }

    def totals(self):
        rows = self.db.execute(
            "SELECT payload FROM executions"
        ).fetchall()

        result = {
            "execution_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cached_input_tokens_known": 0,
            "unknown_cache_records": 0,
        }

        for (payload,) in rows:
            record = json.loads(payload)

            if record["execution_kind"] != "LIVE":
                continue

            usage = parse_usage(record["usage"])

            result["execution_count"] += 1

            for key in (
                "input_tokens",
                "output_tokens",
                "total_tokens",
            ):
                result[key] += usage[key]

            cached = usage["cached_input_tokens"]

            if cached is None:
                result["unknown_cache_records"] += 1
            else:
                result[
                    "cached_input_tokens_known"
                ] += cached

        return result


def decide_continuation(
    current_provider,
    failure,
    provider_states,
    attempted=(),
    checkpoint_verified=False,
    active_job=False,
    pending_approval=False,
    side_effects_uncertain=False,
    retry_count=0,
    retry_limit=2,
):
    """Return a decision, never execute a provider."""

    if current_provider not in PROVIDERS:
        raise ValueError("Unknown provider")

    if active_job:
        return {"action": "WAIT_ACTIVE_JOB"}

    if side_effects_uncertain:
        return {"action": "RECONCILE_SIDE_EFFECTS"}

    if pending_approval:
        return {"action": "WAIT_APPROVAL"}

    if failure == "SUCCESS":
        return {"action": "CONTINUE_NEXT_GATE"}

    if failure in {
        "SECURITY_DENIED",
        "PERMISSION_DENIED",
        "DATA_INTEGRITY_ERROR",
    }:
        return {"action": "STOP_SECURITY"}

    if failure == "QA_FAILED":
        return {"action": "DEBUG_CURRENT_TASK"}

    if failure == "AUTH_REQUIRED":
        return {"action": "WAIT_AUTHENTICATION"}

    if failure == "CONTEXT_LIMIT":
        if not checkpoint_verified:
            return {"action": "CREATE_CHECKPOINT"}

        return {"action": "COMPACT_OR_NEW_SESSION"}

    if failure not in {
        "TRANSIENT_ERROR",
        "CONFIRMED_QUOTA",
        "PROVIDER_UNAVAILABLE",
    }:
        return {"action": "STOP_UNCLASSIFIED_ERROR"}

    if not checkpoint_verified:
        return {"action": "CREATE_CHECKPOINT"}

    if (
        failure == "TRANSIENT_ERROR"
        and retry_count < retry_limit
    ):
        return {
            "action": "RETRY_CURRENT_PROVIDER",
            "provider": current_provider,
        }

    for candidate in ("codex", "claude", "antigravity", "gemini"):
        if candidate == current_provider:
            continue

        if candidate in attempted:
            continue

        state = provider_states.get(candidate, {})

        if not all(
            state.get(key) is True
            for key in (
                "authenticated",
                "live_verified",
                "execution_authorized",
                "scope_compatible",
                "available",
            )
        ):
            continue

        if candidate == "antigravity":
            if state.get("billing_mode") != "STARTER_QUOTA" or state.get("credit_fallback_configured") is not False:
                continue
        elif state.get("billing_mode") != "SUBSCRIPTION":
            continue

        return {
            "action": "FAILOVER_PROVIDER",
            "provider": candidate,
            "requires_checkpoint": True,
        }

    return {"action": "WAIT_PROVIDER_AVAILABLE"}
