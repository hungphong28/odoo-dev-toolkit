"""Persistent task state, evidence reuse and loop detection."""

import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path


SCHEMA = 1

IDENTIFIER = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"
)

DIGEST = re.compile(r"^[a-f0-9]{64}$")

GATES = (
    "safety",
    "source",
    "qa",
    "git_pr",
    "dev_deploy",
    "dev_uat",
    "release",
    "prod_acceptance",
    "cleanup_context",
)

PROVIDERS = {"codex", "claude", "gemini", "antigravity", "manual"}

MAX_STATE_BYTES = 4 * 1024 * 1024
MAX_EVIDENCE_BYTES = 128 * 1024 * 1024


def now():
    return datetime.datetime.now(
        datetime.timezone.utc
    ).isoformat()


def identifier(value):
    if not isinstance(value, str):
        raise ValueError("Invalid identifier")

    if not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid identifier")

    return value


def fingerprint(value):
    if not isinstance(value, str):
        raise ValueError("Invalid fingerprint")

    if not DIGEST.fullmatch(value):
        raise ValueError("Invalid fingerprint")

    return value


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def hash_value(value):
    return hashlib.sha256(
        canonical(value)
    ).hexdigest()


def private_directory(path):
    path = Path(path).absolute()

    if path.is_symlink():
        raise ValueError("Directory symlink rejected")

    path.mkdir(
        mode=0o700,
        parents=True,
        exist_ok=True,
    )

    info = path.stat()

    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Unsafe state directory")

    return path.resolve(strict=True)


def open_private(path, flags):
    fd = os.open(
        path,
        flags | os.O_NOFOLLOW | os.O_NONBLOCK,
        0o600,
    )

    info = os.fstat(fd)

    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink != 1
        or info.st_mode & 0o077
    ):
        os.close(fd)
        raise ValueError("Unsafe private file")

    return fd


def evidence_hash(path):
    path = Path(path)

    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )

    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_size > MAX_EVIDENCE_BYTES
        ):
            raise ValueError("Unsafe evidence file")

        digest = hashlib.sha256()
        total = 0

        while True:
            block = stream.read(1024 * 1024)

            if not block:
                break

            total += len(block)

            if total > MAX_EVIDENCE_BYTES:
                raise ValueError("Evidence exceeds limit")

            digest.update(block)

        after = os.fstat(stream.fileno())

        if (
            info.st_size != after.st_size
            or info.st_mtime_ns != after.st_mtime_ns
            or info.st_ctime_ns != after.st_ctime_ns
        ):
            raise ValueError("Evidence changed while reading")

        return digest.hexdigest()


class TaskStore:

    def __init__(self, directory):
        self.root = private_directory(directory)
        self.state_path = self.root / "state.json"
        self.lock_path = self.root / ".state.lock"

    @contextlib.contextmanager
    def lock(self):
        fd = open_private(
            self.lock_path,
            os.O_CREAT | os.O_RDWR,
        )

        try:
            try:
                fcntl.flock(
                    fd,
                    fcntl.LOCK_EX | fcntl.LOCK_NB,
                )
            except BlockingIOError as exc:
                raise RuntimeError(
                    "TASK_STATE_BUSY"
                ) from exc

            yield

        finally:
            os.close(fd)

    def _load(self):
        fd = open_private(
            self.state_path,
            os.O_RDONLY,
        )

        with os.fdopen(fd, "rb") as stream:
            data = stream.read(MAX_STATE_BYTES + 1)

        if len(data) > MAX_STATE_BYTES:
            raise ValueError("State exceeds size limit")

        state = json.loads(data)

        if state.get("schema") != SCHEMA:
            raise ValueError("Unsupported state schema")

        return state

    def _save(self, state):
        state["updated_at"] = now()
        data = canonical(state)

        if len(data) > MAX_STATE_BYTES:
            raise ValueError("State exceeds size limit")

        fd, temp = tempfile.mkstemp(
            prefix=".state.",
            dir=self.root,
        )

        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())

            os.replace(temp, self.state_path)

            dirfd = os.open(
                self.root,
                os.O_RDONLY | os.O_DIRECTORY,
            )

            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)

        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def initialize(
        self,
        project,
        task,
        baseline,
        scope,
        provider="manual",
    ):
        identifier(project)
        identifier(task)
        fingerprint(baseline)
        fingerprint(scope)

        if provider not in PROVIDERS:
            raise ValueError("Unsupported provider")

        with self.lock():
            if (
                self.state_path.exists()
                or self.state_path.is_symlink()
            ):
                raise FileExistsError("Task already exists")

            state = {
                "schema": SCHEMA,
                "project": project,
                "task": task,
                "baseline": baseline,
                "scope": scope,
                "provider": provider,
                "status": "active",
                "created_at": now(),
                "revision": 0,
                "gates": {},
                "attempts": [],
                "handoffs": [],
            }

            self._save(state)

            return state

    def read(self):
        with self.lock():
            return self._load()

    def record_gate(
        self,
        gate,
        outcome,
        exit_code,
        evidence,
        inputs,
    ):
        if gate not in GATES:
            raise ValueError("Unknown gate")

        if outcome not in {"PASS", "FAIL"}:
            raise ValueError("Invalid outcome")

        if not isinstance(exit_code, int):
            raise ValueError("Invalid exit code")

        if not 0 <= exit_code <= 255:
            raise ValueError("Invalid exit code")

        if (outcome == "PASS") != (exit_code == 0):
            raise ValueError("Outcome/exit code mismatch")

        fingerprint(inputs)

        path = Path(evidence).absolute()

        if path.is_symlink():
            raise ValueError("Evidence symlink rejected")

        path = path.resolve(strict=True)
        digest = evidence_hash(path)

        with self.lock():
            state = self._load()

            if state["status"] != "active":
                raise RuntimeError("Task is not active")

            if self._unresolved(state):
                raise RuntimeError("JOB_RECONCILIATION_REQUIRED")

            index = GATES.index(gate)

            if outcome == "PASS":
                for prior in GATES[:index]:
                    if not self._reusable(
                        state, prior, None
                    ):
                        raise RuntimeError(
                            "Prior gate not verified: "
                            + prior
                        )

            # Updating an earlier gate invalidates
            # downstream acceptance.
            for later in GATES[index + 1:]:
                state["gates"].pop(later, None)

            state["gates"][gate] = {
                "outcome": outcome,
                "exit_code": exit_code,
                "evidence": str(path),
                "sha256": digest,
                "inputs": inputs,
                "baseline": state["baseline"],
                "scope": state["scope"],
                "recorded_at": now(),
            }

            state["revision"] += 1
            self._save(state)

            return state["gates"][gate]

    def _reusable(self, state, gate, inputs):
        record = state["gates"].get(gate)

        if not record:
            return False

        if (
            record["outcome"] != "PASS"
            or record["exit_code"] != 0
            or record["baseline"] != state["baseline"]
            or record["scope"] != state["scope"]
        ):
            return False

        if inputs is not None:
            if record["inputs"] != inputs:
                return False

        try:
            return (
                evidence_hash(record["evidence"])
                == record["sha256"]
            )
        except (OSError, ValueError):
            return False

    def reusable(self, gate, inputs):
        if gate not in GATES:
            raise ValueError("Unknown gate")

        fingerprint(inputs)

        with self.lock():
            state = self._load()

            for prior in GATES[:GATES.index(gate)]:
                if not self._reusable(
                    state, prior, None
                ):
                    return False

            return self._reusable(
                state, gate, inputs
            )

    def attempt(
        self,
        problem,
        approach,
        outcome,
    ):
        fingerprint(problem)
        fingerprint(approach)

        if outcome not in {"PASS", "FAIL"}:
            raise ValueError("Invalid attempt outcome")

        with self.lock():
            state = self._load()

            if state["status"] != "active":
                raise RuntimeError("Task is not active")

            previous = [
                item
                for item in state["attempts"]
                if item["problem"] == problem
            ]

            # A successful resolution starts a new
            # failure sequence for this problem.
            last_success = -1

            for index, item in enumerate(previous):
                if item["outcome"] == "PASS":
                    last_success = index

            failures = [
                item
                for item in previous[last_success + 1:]
                if item["outcome"] == "FAIL"
            ]

            if any(
                item["approach"] == approach
                for item in failures
            ):
                return {
                    "decision": "BLOCK_REPEAT",
                    "failures": len(failures),
                }

            if len(failures) >= 3:
                return {
                    "decision": "REVIEW_REQUIRED",
                    "failures": len(failures),
                }

            state["attempts"].append({
                "problem": problem,
                "approach": approach,
                "outcome": outcome,
                "recorded_at": now(),
            })

            state["revision"] += 1
            self._save(state)

            count = len(failures) + (
                1 if outcome == "FAIL" else 0
            )

            return {
                "decision": (
                    "REVIEW_REQUIRED"
                    if count >= 3
                    else "RECORDED"
                ),
                "failures": count,
            }

    def handoff(self, provider, reason, expected_revision=None, source_evidence=None):
        if provider not in PROVIDERS:
            raise ValueError("Unsupported provider")

        allowed = {
            "manual",
            "confirmed_quota",
            "provider_unavailable",
            "session_context_limit",
        }

        if reason not in allowed:
            raise ValueError("Invalid handoff reason")

        with self.lock():
            state = self._load()

            if state["status"] != "active":
                raise RuntimeError("Task is not active")

            if self._unresolved(state):
                raise RuntimeError("JOB_RECONCILIATION_REQUIRED")

            if expected_revision is not None:
                self._expect_revision(state, expected_revision)

            for item in state.get("checkpoints", []):
                try:
                    valid = (item["baseline"] == state["baseline"]
                             and item["scope"] == state["scope"]
                             and evidence_hash(item["evidence"]) == item["sha256"])
                except (OSError, ValueError, KeyError):
                    valid = False
                if not valid:
                    raise RuntimeError("CHECKPOINT_INTEGRITY_REQUIRED")

            if state["provider"] == provider:
                raise ValueError("Provider unchanged")

            if source_evidence is not None:
                if expected_revision is None:
                    raise ValueError("SOURCE_REVISION_REQUIRED")
                path = Path(source_evidence).absolute()
                state.setdefault("checkpoints", []).append(dict(kind="source", evidence=str(path), sha256=evidence_hash(path), baseline=state["baseline"], scope=state["scope"], recorded_at=now()))

            state["handoffs"].append({
                "from": state["provider"],
                "to": provider,
                "reason": reason,
                "recorded_at": now(),
            })

            state["provider"] = provider
            state["revision"] += 1
            self._save(state)

            return self._resume(state)

    def checkpoint(self, kind, evidence, expected_revision):
        """Store evidence references, never credentials or raw prompts."""
        if kind not in {"decision", "lesson", "source", "session", "release"}:
            raise ValueError("Invalid checkpoint kind")
        path = Path(evidence).absolute()
        digest = evidence_hash(path)
        with self.lock():
            state = self._load()
            self._expect_revision(state, expected_revision)
            item = dict(kind=kind, evidence=str(path), sha256=digest,
                        baseline=state["baseline"], scope=state["scope"],
                        recorded_at=now())
            state.setdefault("checkpoints", []).append(item)
            state["revision"] += 1
            self._save(state)
            return item

    @staticmethod
    def _expect_revision(state, expected):
        if type(expected) is not int or state["revision"] != expected:
            raise RuntimeError("STALE_TASK_REVISION")
        if state["status"] != "active":
            raise RuntimeError("Task is not active")

    def job_start(self, job, expected_revision):
        identifier(job)
        with self.lock():
            state = self._load()
            self._expect_revision(state, expected_revision)
            jobs = state.setdefault("jobs", {})
            if job in jobs or self._unresolved(state):
                raise RuntimeError("JOB_RECONCILIATION_REQUIRED")
            jobs[job] = dict(state="STARTED", provider=state["provider"], recorded_at=now())
            state["revision"] += 1
            self._save(state)
            return jobs[job]

    def job_reconcile(self, job, evidence, expected_revision):
        """Explicit operator reconciliation; evidence is not proof of process exit."""
        identifier(job)
        path = Path(evidence).absolute()
        digest = evidence_hash(path)
        with self.lock():
            state = self._load()
            self._expect_revision(state, expected_revision)
            item = state.get("jobs", {}).get(job)
            if not item or item["state"] != "STARTED":
                raise RuntimeError("NO_UNRESOLVED_JOB")
            item.update(state="RECONCILED", evidence=str(path), sha256=digest, reconciled_at=now())
            state["revision"] += 1
            self._save(state)
            return item

    def strict_resume(self, baseline, scope, inputs):
        fingerprint(baseline)
        fingerprint(scope)
        if set(inputs) != set(GATES):
            raise ValueError("All gate input fingerprints required")
        for value in inputs.values():
            fingerprint(value)
        with self.lock():
            state = self._load()
            result = self._resume(state)
            result.update(verified_gates=[], next_gate=None, action="STOP_SCOPE_DRIFT")
            if (baseline, scope) != (state["baseline"], state["scope"]):
                return result
            if self._unresolved(state):
                result["action"] = "RECONCILE_SIDE_EFFECTS"
                return result
            for gate in GATES:
                if not self._reusable(state, gate, inputs[gate]):
                    result.update(next_gate=gate, action="REVIEW_NEXT_GATE")
                    break
                result["verified_gates"].append(gate)
            else:
                result["action"] = "REVIEW_COMPLETION"
            result["input_revalidation_required"] = False
            return result

    @staticmethod
    def _unresolved(state):
        for item in state.get("jobs", {}).values():
            if item["state"] != "RECONCILED":
                return True
            try:
                if evidence_hash(item["evidence"]) != item["sha256"]:
                    return True
            except (OSError, ValueError):
                return True
        return False

    def _resume(self, state):
        next_gate = None
        valid = []

        for gate in GATES:
            if self._reusable(state, gate, None):
                valid.append(gate)
            else:
                next_gate = gate
                break

        return {
            "project": state["project"],
            "task": state["task"],
            "baseline": state["baseline"],
            "scope": state["scope"],
            "provider": state["provider"],
            "revision": state["revision"],
            "verified_gates": valid,
            "next_gate": next_gate,
            "attempt_count": len(state["attempts"]),
            "handoff_count": len(state["handoffs"]),
            "approval_granted": False,
            "execution_authorized": False,
            "input_revalidation_required": True,
            "job_reconciliation_required": self._unresolved(state),
        }

    def resume(self):
        with self.lock():
            return self._resume(self._load())


@contextlib.contextmanager
def workspace_writer_lock(directory):
    root = private_directory(directory)

    fd = open_private(
        root / ".workspace-writer.lock",
        os.O_CREAT | os.O_RDWR,
    )

    try:
        try:
            fcntl.flock(
                fd,
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )
        except BlockingIOError as exc:
            raise RuntimeError(
                "WORKSPACE_WRITER_BUSY"
            ) from exc

        yield

    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--state-dir", required=True)

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    init = commands.add_parser("init")
    init.add_argument("project")
    init.add_argument("task")
    init.add_argument("baseline")
    init.add_argument("scope")
    init.add_argument(
        "--provider",
        default="manual",
    )

    commands.add_parser("status")
    commands.add_parser("resume")

    gate = commands.add_parser("gate")
    gate.add_argument("gate")
    gate.add_argument("outcome")
    gate.add_argument("exit_code", type=int)
    gate.add_argument("evidence")
    gate.add_argument("inputs")

    reuse = commands.add_parser("reuse")
    reuse.add_argument("gate")
    reuse.add_argument("inputs")

    attempt = commands.add_parser("attempt")
    attempt.add_argument("problem")
    attempt.add_argument("approach")
    attempt.add_argument("outcome")

    handoff = commands.add_parser("handoff")
    handoff.add_argument("provider")
    handoff.add_argument("reason")
    handoff.add_argument("--revision", type=int)

    cp = commands.add_parser("checkpoint")
    cp.add_argument("kind")
    cp.add_argument("evidence")
    cp.add_argument("revision", type=int)
    js = commands.add_parser("job-start")
    js.add_argument("job")
    js.add_argument("revision", type=int)
    jr = commands.add_parser("job-reconcile")
    jr.add_argument("job")
    jr.add_argument("evidence")
    jr.add_argument("revision", type=int)
    sr = commands.add_parser("strict-resume")
    sr.add_argument("baseline")
    sr.add_argument("scope")
    sr.add_argument("inputs_json")
    args = parser.parse_args()
    store = TaskStore(args.state_dir)

    if args.command == "init":
        result = store.initialize(
            args.project,
            args.task,
            args.baseline,
            args.scope,
            args.provider,
        )

    elif args.command == "status":
        result = store.read()

    elif args.command == "resume":
        result = store.resume()

    elif args.command == "gate":
        result = store.record_gate(
            args.gate,
            args.outcome,
            args.exit_code,
            args.evidence,
            args.inputs,
        )

    elif args.command == "reuse":
        result = {
            "reusable": store.reusable(
                args.gate,
                args.inputs,
            )
        }

    elif args.command == "attempt":
        result = store.attempt(
            args.problem,
            args.approach,
            args.outcome,
        )

    elif args.command == "checkpoint":
        result = store.checkpoint(args.kind, args.evidence, args.revision)
    elif args.command == "job-start":
        result = store.job_start(args.job, args.revision)
    elif args.command == "job-reconcile":
        result = store.job_reconcile(args.job, args.evidence, args.revision)
    elif args.command == "strict-resume":
        result = store.strict_resume(args.baseline, args.scope, json.loads(args.inputs_json))
    else:
        result = store.handoff(
            args.provider,
            args.reason,
            expected_revision=args.revision,
        )

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
