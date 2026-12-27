"""Static context preparation; never grants transfer authority."""

import copy
import hashlib
import json
import re
from pathlib import PurePosixPath

from context_optimizer import encoded
from context_snapshot import retrieve as snapshot_retrieve


VERSION = 1

IDENTIFIER = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}"
)

HEX64 = re.compile(r"[0-9a-f]{64}")
HEX40 = re.compile(r"[0-9a-f]{40}")

SENSITIVE_NAMES = {
    ".env",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "auth.json",
    "credentials.json",
    "secrets.json",
    "id_rsa",
    "id_ed25519",
    "odoo.conf",
    "pgpass",
    ".pgpass",
}

SENSITIVE_SUFFIXES = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".kdbx",
    ".sql",
    ".dump",
    ".backup",
)

PATTERNS = {
    "PRIVATE_KEY": re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    ),
    "GITHUB_TOKEN": re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}"
        r"|github_pat_[A-Za-z0-9_]{20,})\b"
    ),
    "API_TOKEN": re.compile(
        r"\bsk-[A-Za-z0-9_-]{20,}\b"
    ),
    "AWS_ACCESS_KEY": re.compile(
        r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    ),
    "GOOGLE_API_KEY": re.compile(
        r"\bAIza[A-Za-z0-9_-]{35}\b"
    ),
    "JWT": re.compile(
        r"\beyJ[A-Za-z0-9_-]{8,}"
        r"\.[A-Za-z0-9_-]{8,}"
        r"\.[A-Za-z0-9_-]{8,}\b"
    ),
    "BEARER_TOKEN": re.compile(
        r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{20,}"
    ),
    "CREDENTIAL_ASSIGNMENT": re.compile(
        r"""(?ix)
        \b(?:password|passwd|db_password|
        api_key|api_secret|access_token|
        refresh_token|client_secret|
        secret_key|authorization)\b
        \s*['"]?\s*[:=]\s*
        ['"][^'"\r\n]{4,}['"]
        """
    ),
    "CREDENTIAL_URI": re.compile(
        r"(?i)\b(?:postgres(?:ql)?|mysql|"
        r"redis|https?)://[^/\s:@]+:"
        r"[^@\s/]+@"
    ),
}


def canonical(value):

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest(value):

    return hashlib.sha256(
        canonical(value)
    ).hexdigest()


def validate_id(value):

    if (
        not isinstance(value, str)
        or not IDENTIFIER.fullmatch(value)
    ):
        raise ValueError("INVALID_SCOPE_IDENTIFIER")

    return value


def validate_hash(value, pattern=HEX64):

    if (
        not isinstance(value, str)
        or not pattern.fullmatch(value)
    ):
        raise ValueError("INVALID_FINGERPRINT")

    return value


def validate_path(value):

    if not isinstance(value, str) or not value:
        raise ValueError("INVALID_SOURCE_PATH")

    if "\\" in value or "\0" in value:
        raise ValueError("INVALID_SOURCE_PATH")

    path = PurePosixPath(value)

    if (
        path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != value
        or value == "."
    ):
        raise ValueError("INVALID_SOURCE_PATH")

    return path


def normalize_scope(scope):

    if not isinstance(scope, (list, tuple)):
        raise ValueError("INVALID_PATH_SCOPE")

    if not 1 <= len(scope) <= 128:
        raise ValueError("INVALID_PATH_SCOPE")

    paths = sorted({
        validate_path(path).as_posix()
        for path in scope
    })

    return paths


def in_scope(path, scope):

    return any(
        path == prefix
        or path.startswith(prefix + "/")
        for prefix in scope
    )


def inspect_record(record, scope):

    path = record["path"]
    parsed = validate_path(path)

    if not in_scope(path, scope):
        raise ValueError("SOURCE_OUTSIDE_APPROVED_SCOPE")

    validate_hash(record["sha256"])

    source = record["source"]

    if not isinstance(source, str):
        raise ValueError("INVALID_SOURCE_CONTENT")

    start = record["start_line"]
    end = record["end_line"]

    if (
        type(start) is not int
        or type(end) is not int
        or start < 1
        or end < start
    ):
        raise ValueError("INVALID_SOURCE_RANGE")

    parts = [part.lower() for part in parsed.parts]
    name = parts[-1]

    findings = set()

    if (
        name in SENSITIVE_NAMES
        or name.startswith(".env.")
        or name.endswith(SENSITIVE_SUFFIXES)
        or any(
            part in {
                ".ssh", ".aws", ".gnupg",
                ".git", "secrets", "credentials"
            }
            for part in parts
        )
    ):
        findings.add("SENSITIVE_PATH")

    # Scan all string-bearing record metadata,
    # including the source window.

    content = canonical(record).decode("utf-8")

    for label, pattern in PATTERNS.items():

        if (
            pattern.search(source)
            or pattern.search(content)
            or pattern.search(path)
        ):
            findings.add(label)

    if findings:

        # Never include the matched secret or source
        # in exceptions or audit output.

        raise ValueError(
            "SENSITIVE_CONTEXT:"
            + ",".join(sorted(findings))
        )

    return (
        path,
        record["sha256"],
        start,
        end,
    )


def context_digest(pages):

    data = encoded(pages)

    if isinstance(data, str):
        data = data.encode("utf-8")

    return hashlib.sha256(data).hexdigest()


def validate_pages(pages, scope, source_hashes,
                   max_total_bytes):

    if not isinstance(pages, list) or not pages:
        raise ValueError("EMPTY_CONTEXT")

    if (
        type(max_total_bytes) is not int
        or not 1024 <= max_total_bytes <= 2000000
    ):
        raise ValueError("INVALID_TOTAL_BUDGET")

    if not isinstance(source_hashes, dict):
        raise ValueError("INVALID_SOURCE_HASHES")

    seen = set()
    observed = {}

    for page in pages:

        if not isinstance(page, dict):
            raise ValueError("INVALID_CONTEXT_PAGE")

        records = page.get("records")

        if not isinstance(records, list) or not records:
            raise ValueError("EMPTY_CONTEXT_PAGE")

        for record in records:

            identity = inspect_record(record, scope)

            if identity in seen:
                raise ValueError("DUPLICATE_CONTEXT_RECORD")

            seen.add(identity)

            path, fingerprint, _, _ = identity

            if source_hashes.get(path) != fingerprint:
                raise ValueError("SOURCE_HASH_MISMATCH")

            if (
                path in observed
                and observed[path] != fingerprint
            ):
                raise ValueError("SOURCE_HASH_DRIFT")

            observed[path] = fingerprint

    if observed != source_hashes:
        raise ValueError("SOURCE_INVENTORY_MISMATCH")

    size = len(canonical(pages))

    if size > max_total_bytes:
        raise ValueError("CONTEXT_BUDGET_EXCEEDED")

    return size, len(seen)


def prepare(snapshot, project, task, allowed_paths,
            max_total_bytes=262144):

    project = validate_id(project)
    task = validate_id(task)

    scope = normalize_scope(allowed_paths)

    if snapshot.get("snapshot_verified") is not True:
        raise ValueError("UNVERIFIED_SNAPSHOT")

    if snapshot.get("indexed_query_complete") is not True:
        raise ValueError("INCOMPLETE_CONTEXT")

    if snapshot.get("external_transfer_authorized") is not False:
        raise ValueError("UNEXPECTED_TRANSFER_AUTHORITY")

    commit = validate_hash(
        snapshot["commit"], HEX40
    )

    graph_hash = validate_hash(
        snapshot["graph_sha256"]
    )

    source_hashes = snapshot["source_hashes"]
    context = snapshot["context"]

    for flag in (
        "complete",
        "source_verified",
        "index_exhausted",
    ):
        if context.get(flag) is not True:
            raise ValueError("INCOMPLETE_CONTEXT")

    if context.get("external_transfer_authorized") is not False:
        raise ValueError("UNEXPECTED_TRANSFER_AUTHORITY")

    pages = context["pages"]

    fingerprint = context_digest(pages)

    if fingerprint != snapshot["context_sha256"]:
        raise ValueError("CONTEXT_FINGERPRINT_MISMATCH")

    size, count = validate_pages(
        pages,
        scope,
        source_hashes,
        max_total_bytes,
    )

    # Detach the prepared bundle from mutable
    # caller-owned objects.

    body = copy.deepcopy({
        "version": VERSION,
        "project": project,
        "task": task,
        "commit": commit,
        "graph_sha256": graph_hash,
        "context_sha256": fingerprint,
        "allowed_paths": scope,
        "source_hashes": source_hashes,
        "pages": pages,
        "payload_bytes": size,
        "record_count": count,
        "max_total_bytes": max_total_bytes,
        "snapshot_verified": True,
        "indexed_query_complete": True,
        "heuristic_secret_scan_passed": True,
        "semantic_completeness_verified": False,
        "sensitive_data_absence_verified": False,
        "provider_tokens_verified": False,
        "external_transfer_authorized": False,
        "execution_authorized": False,
    })

    return {
        "body": body,
        "bundle_sha256": digest(body),
    }


def verify(bundle, project, task, commit,
           expected_sha256):

    validate_id(project)
    validate_id(task)
    validate_hash(commit, HEX40)
    validate_hash(expected_sha256)

    if set(bundle) != {"body", "bundle_sha256"}:
        raise ValueError("INVALID_BUNDLE")

    body = bundle["body"]

    actual = digest(body)

    if (
        actual != expected_sha256
        or bundle["bundle_sha256"] != actual
    ):
        raise ValueError("BUNDLE_FINGERPRINT_MISMATCH")

    if (
        body["project"] != project
        or body["task"] != task
        or body["commit"] != commit
    ):
        raise ValueError("BUNDLE_SCOPE_MISMATCH")

    if body["version"] != VERSION:
        raise ValueError("UNSUPPORTED_BUNDLE_VERSION")

    for flag in (
        "external_transfer_authorized",
        "execution_authorized",
        "semantic_completeness_verified",
        "sensitive_data_absence_verified",
        "provider_tokens_verified",
    ):
        if body.get(flag) is not False:
            raise ValueError("UNEXPECTED_BUNDLE_AUTHORITY")

    for flag in (
        "snapshot_verified",
        "indexed_query_complete",
        "heuristic_secret_scan_passed",
    ):
        if body.get(flag) is not True:
            raise ValueError("UNVERIFIED_BUNDLE")

    validate_hash(body["graph_sha256"])

    if context_digest(body["pages"]) != body["context_sha256"]:
        raise ValueError("CONTEXT_FINGERPRINT_MISMATCH")

    scope = normalize_scope(body["allowed_paths"])

    size, count = validate_pages(
        body["pages"],
        scope,
        body["source_hashes"],
        body["max_total_bytes"],
    )

    if (
        size != body["payload_bytes"]
        or count != body["record_count"]
    ):
        raise ValueError("BUNDLE_ACCOUNTING_MISMATCH")

    return {
        "bundle_verified": True,
        "bundle_sha256": actual,
        "payload_bytes": size,
        "record_count": count,
        "external_transfer_authorized": False,
        "execution_authorized": False,
    }


def retrieve_and_prepare(
    root, database, commit, queries,
    project, task, allowed_paths,
    max_page_bytes=65536,
    max_total_bytes=262144,
    radius=12,
):

    snapshot = snapshot_retrieve(
        root,
        database,
        commit,
        queries,
        max_bytes=max_page_bytes,
        radius=radius,
    )

    return prepare(
        snapshot,
        project,
        task,
        allowed_paths,
        max_total_bytes=max_total_bytes,
    )
