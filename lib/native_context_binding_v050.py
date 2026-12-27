"""Offline context binding to the existing native runtime.

This module never reserves approval, releases a model,
dispatches a request or grants transfer authority.
"""

import hashlib
import pathlib
import re

import native_runner_v050 as runner

from secure_context_bundle import digest

from native_context_adapter_v050 import (
    verify as verify_context,
    audit_metadata,
)


VERSION = 1


def binding_fingerprint(scope):

    if scope.get("mode") != "PROJECT_CONTEXT_OFFLINE_PLAN":
        raise ValueError("INVALID_OFFLINE_SCOPE")

    return digest({
        "domain": "MAX_PROJECT_CONTEXT_BINDING_V1",
        "scope": scope,
    })


def file_hash(path):

    return hashlib.sha256(
        pathlib.Path(path).read_bytes()
    ).hexdigest()


def runtime_identity():

    import native_approval_v050
    import native_dispatch_v050
    import native_context_adapter_v050
    import secure_context_bundle
    import context_snapshot
    import unified_task_context
    import exhaustive_context
    import context_optimizer
    import source_graph

    modules = (
        runner,
        native_approval_v050,
        native_dispatch_v050,
        native_context_adapter_v050,
        secure_context_bundle,
        context_snapshot,
        unified_task_context,
        exhaustive_context,
        context_optimizer,
        source_graph,
    )

    return {
        module.__name__: file_hash(module.__file__)
        for module in modules
    }


def bind(
    prepared,
    bundle,
    provider,
    project,
    task,
    commit,
    expected_bundle_sha256,
    expected_scope_sha256,
    task_text,
    max_prompt_bytes=524288,
):

    verified = verify_context(
        prepared,
        bundle,
        provider,
        project,
        task,
        commit,
        expected_bundle_sha256,
        expected_scope_sha256,
        task_text,
        max_prompt_bytes=max_prompt_bytes,
    )

    if verified["prepared_context_verified"] is not True:
        raise ValueError("CONTEXT_NOT_VERIFIED")

    if (
        verified["execution_authorized"] is not False
        or verified["external_transfer_authorized"]
        is not False
    ):
        raise ValueError("UNEXPECTED_AUTHORITY")

    runtime = runtime_identity()

    metadata = audit_metadata(prepared)

    scope = {
        "version": VERSION,
        "mode": "PROJECT_CONTEXT_OFFLINE_PLAN",
        "project": project,
        "task": task,
        "provider": provider,
        "commit": commit,
        "bundle_sha256": expected_bundle_sha256,
        "context_scope_sha256": expected_scope_sha256,
        "context_sha256": metadata["context_sha256"],
        "graph_sha256": metadata["graph_sha256"],
        "prompt_sha256": metadata["prompt_sha256"],
        "prompt_bytes": metadata["prompt_bytes"],
        "runner_sha256": runtime["native_runner_v050"],
        "runtime_files": runtime,
        "external_transfer_authorized": False,
        "execution_authorized": False,
        "semantic_completeness_verified": False,
    }

    return {
        "scope": scope,
        "scope_fingerprint": binding_fingerprint(scope),
        "status": "OFFLINE_PLAN",
        "approval_reserved": False,
        "provider_invoked": False,
    }


def verify_binding(
    binding,
    expected_fingerprint,
    prepared,
    bundle,
    provider,
    project,
    task,
    commit,
    expected_bundle_sha256,
    expected_scope_sha256,
    task_text,
    max_prompt_bytes=524288,
):

    if (
        not isinstance(expected_fingerprint, str)
        or not re.fullmatch(
            r"[0-9a-f]{64}",
            expected_fingerprint,
        )
    ):
        raise ValueError("INVALID_BINDING_FINGERPRINT")

    expected = bind(
        prepared,
        bundle,
        provider,
        project,
        task,
        commit,
        expected_bundle_sha256,
        expected_scope_sha256,
        task_text,
        max_prompt_bytes=max_prompt_bytes,
    )

    if expected["scope_fingerprint"] != expected_fingerprint:
        raise ValueError("RUNTIME_BINDING_DRIFT")

    if binding != expected:
        raise ValueError("RUNTIME_BINDING_MISMATCH")

    return {
        "binding_verified": True,
        "scope_fingerprint": expected_fingerprint,
        "provider": provider,
        "status": "OFFLINE_PLAN",
        "approval_reserved": False,
        "external_transfer_authorized": False,
        "execution_authorized": False,
        "provider_invoked": False,
    }
