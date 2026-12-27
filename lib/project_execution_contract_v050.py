"""Offline execution contract for verified project context.

This module does not issue approvals, reserve executions,
invoke providers or authorize external source transfer.
"""

import copy
import hashlib
import json
import os
import pathlib
import re
import stat

from secure_context_bundle import digest, PATTERNS

from native_context_binding_v050 import (
    bind,
    verify_binding,
)

VERSION = 1

CHECKPOINT_LIMIT = 65536

STATES = frozenset({
    "PREPARED",
    "REVIEW_REQUIRED",
    "BLOCKED",
})

PROVIDERS = frozenset({
    "codex",
    "claude",
    "antigravity",
})


def file_sha256(path):

    return hashlib.sha256(
        pathlib.Path(path).read_bytes()
    ).hexdigest()


def validate_criteria(criteria):

    if (
        not isinstance(criteria, (list, tuple))
        or not 1 <= len(criteria) <= 32
    ):
        raise ValueError("INVALID_ACCEPTANCE_CRITERIA")

    result = []
    seen = set()

    for item in criteria:

        if not isinstance(item, str):
            raise ValueError("INVALID_ACCEPTANCE_CRITERIA")

        value = item.strip()

        if (
            not value
            or "\0" in value
            or len(value.encode("utf-8")) > 2048
        ):
            raise ValueError("INVALID_ACCEPTANCE_CRITERIA")

        for label, pattern in PATTERNS.items():

            if pattern.search(value):
                raise ValueError(
                    "SENSITIVE_ACCEPTANCE_CRITERIA:" + label
                )

        if value in seen:
            raise ValueError("DUPLICATE_ACCEPTANCE_CRITERIA")

        seen.add(value)
        result.append(value)

    return result


def make_plan(
    binding,
    expected_binding_sha256,
    context_args,
    criteria,
    max_prompt_bytes=524288,
):

    verified = verify_binding(
        binding,
        expected_binding_sha256,
        *context_args,
        max_prompt_bytes=max_prompt_bytes,
    )

    if verified["binding_verified"] is not True:
        raise ValueError("UNVERIFIED_BINDING")

    if (
        verified["execution_authorized"] is not False
        or verified["external_transfer_authorized"]
        is not False
        or verified["approval_reserved"] is not False
        or verified["provider_invoked"] is not False
    ):
        raise ValueError("UNEXPECTED_AUTHORITY")

    scope = binding["scope"]

    acceptance = validate_criteria(criteria)

    body = {
        "version": VERSION,
        "domain": "MAX_PROJECT_EXECUTION_PLAN_V1",
        "project": scope["project"],
        "task": scope["task"],
        "provider": scope["provider"],
        "commit": scope["commit"],
        "binding_sha256": expected_binding_sha256,
        "bundle_sha256": scope["bundle_sha256"],
        "context_sha256": scope["context_sha256"],
        "prompt_sha256": scope["prompt_sha256"],
        "runner_sha256": scope["runner_sha256"],
        "contract_sha256": file_sha256(__file__),
        "binding_module_sha256": file_sha256(
            bind.__code__.co_filename
        ),
        "runtime_files": copy.deepcopy(
            scope["runtime_files"]
        ),
        "acceptance_criteria": acceptance,
        "acceptance_sha256": digest(acceptance),
        "max_prompt_bytes": max_prompt_bytes,
        "external_transfer_authorized": False,
        "execution_authorized": False,
        "approval_reserved": False,
        "provider_invoked": False,
        "business_acceptance_verified": False,
    }

    return {
        "body": body,
        "plan_sha256": digest(body),
    }


def verify_plan(
    plan,
    expected_plan_sha256,
    binding,
    expected_binding_sha256,
    context_args,
    criteria,
    max_prompt_bytes=524288,
):

    if (
        not isinstance(expected_plan_sha256, str)
        or not re.fullmatch(
            r"[0-9a-f]{64}",
            expected_plan_sha256,
        )
    ):
        raise ValueError("INVALID_PLAN_FINGERPRINT")

    expected = make_plan(
        binding,
        expected_binding_sha256,
        context_args,
        criteria,
        max_prompt_bytes=max_prompt_bytes,
    )

    if expected["plan_sha256"] != expected_plan_sha256:
        raise ValueError("EXECUTION_PLAN_DRIFT")

    if plan != expected:
        raise ValueError("EXECUTION_PLAN_MISMATCH")

    return {
        "plan_verified": True,
        "plan_sha256": expected_plan_sha256,
        "provider": expected["body"]["provider"],
        "approval_reserved": False,
        "execution_authorized": False,
        "external_transfer_authorized": False,
        "provider_invoked": False,
        "business_acceptance_verified": False,
    }


def checkpoint_bytes(plan, state):

    if state not in STATES:
        raise ValueError("INVALID_OFFLINE_STATE")

    if set(plan) != {"body", "plan_sha256"}:
        raise ValueError("INVALID_PLAN")

    body = plan["body"]

    if digest(body) != plan["plan_sha256"]:
        raise ValueError("PLAN_FINGERPRINT_MISMATCH")

    for key in (
        "external_transfer_authorized",
        "execution_authorized",
        "approval_reserved",
        "provider_invoked",
        "business_acceptance_verified",
    ):

        if body.get(key) is not False:
            raise ValueError("UNEXPECTED_AUTHORITY")

    if body.get("provider") not in PROVIDERS:
        raise ValueError("UNSUPPORTED_PROVIDER")

    # Persist only explicit metadata.
    # No prompt, source pages or credentials.

    metadata = {
        "version": VERSION,
        "project": body["project"],
        "task": body["task"],
        "provider": body["provider"],
        "commit": body["commit"],
        "plan_sha256": plan["plan_sha256"],
        "binding_sha256": body["binding_sha256"],
        "bundle_sha256": body["bundle_sha256"],
        "prompt_sha256": body["prompt_sha256"],
        "acceptance_sha256": body["acceptance_sha256"],
        "state": state,
        "execution_authorized": False,
        "external_transfer_authorized": False,
        "provider_invoked": False,
        "automatic_resume": False,
    }

    raw = json.dumps(
        metadata,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    if len(raw) > CHECKPOINT_LIMIT:
        raise ValueError("CHECKPOINT_TOO_LARGE")

    return raw


def save_checkpoint(path, plan, state="PREPARED"):

    path = pathlib.Path(path)

    raw = checkpoint_bytes(plan, state)

    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | os.O_NOFOLLOW
    )

    fd = os.open(path, flags, 0o600)

    try:

        with os.fdopen(fd, "wb") as stream:

            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())

        parent = os.open(
            path.parent,
            os.O_RDONLY | os.O_DIRECTORY,
        )

        try:
            os.fsync(parent)
        finally:
            os.close(parent)

    except BaseException:

        path.unlink(missing_ok=True)
        raise

    return hashlib.sha256(raw).hexdigest()


def load_checkpoint(path, expected_sha256):

    if (
        not isinstance(expected_sha256, str)
        or not re.fullmatch(
            r"[0-9a-f]{64}", expected_sha256
        )
    ):
        raise ValueError("INVALID_CHECKPOINT_FINGERPRINT")

    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )

    with os.fdopen(fd, "rb") as stream:

        info = os.fstat(stream.fileno())

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or info.st_size > CHECKPOINT_LIMIT
        ):
            raise ValueError("UNSAFE_CHECKPOINT_FILE")

        raw = stream.read(CHECKPOINT_LIMIT + 1)

    if len(raw) > CHECKPOINT_LIMIT:
        raise ValueError("CHECKPOINT_TOO_LARGE")

    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("CHECKPOINT_FINGERPRINT_MISMATCH")

    metadata = json.loads(raw)

    if metadata.get("state") not in STATES:
        raise ValueError("INVALID_OFFLINE_STATE")

    for key in (
        "execution_authorized",
        "external_transfer_authorized",
        "provider_invoked",
        "automatic_resume",
    ):

        if metadata.get(key) is not False:
            raise ValueError("UNEXPECTED_AUTHORITY")

    return metadata


def reconcile_checkpoint(
    path,
    expected_checkpoint_sha256,
    plan,
    expected_plan_sha256,
    binding,
    expected_binding_sha256,
    context_args,
    criteria,
    max_prompt_bytes=524288,
):

    verify_plan(
        plan,
        expected_plan_sha256,
        binding,
        expected_binding_sha256,
        context_args,
        criteria,
        max_prompt_bytes=max_prompt_bytes,
    )

    metadata = load_checkpoint(
        path,
        expected_checkpoint_sha256,
    )

    expected = json.loads(
        checkpoint_bytes(
            plan,
            metadata["state"],
        )
    )

    if metadata != expected:
        raise ValueError("CHECKPOINT_SCOPE_MISMATCH")

    return {
        "checkpoint_verified": True,
        "plan_sha256": expected_plan_sha256,
        "previous_state": metadata["state"],
        "next_action": "REVIEW_REQUIRED",
        "automatic_resume": False,
        "execution_authorized": False,
        "external_transfer_authorized": False,
        "provider_invoked": False,
    }
