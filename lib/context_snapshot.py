"""Commit-bound, verified static context snapshots."""

import hashlib
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import tempfile

from context_optimizer import (
    encoded,
    source_bytes,
    sha256,
    verify_identity,
)

from unified_task_context import retrieve as unified


def digest_file(path):

    h = hashlib.sha256()

    with pathlib.Path(path).open("rb") as stream:
        for chunk in iter(
            lambda: stream.read(1024 * 1024), b""
        ):
            h.update(chunk)

    return h.hexdigest()


def git(root, *args):

    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"

    return subprocess.check_output(
        ["git", "-C", str(root), *args],
        env=env,
        stderr=subprocess.PIPE,
        timeout=120,
    )


def verify_git(root, commit):

    if not isinstance(commit, str):
        raise ValueError("INVALID_COMMIT")

    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("INVALID_COMMIT")

    top = pathlib.Path(
        os.fsdecode(
            git(root, "rev-parse", "--show-toplevel")
            .rstrip(b"\n")
        )
    ).resolve()

    if top != root:
        raise ValueError("GIT_ROOT_MISMATCH")

    actual = git(
        root, "rev-parse", "HEAD"
    ).decode().strip()

    if actual != commit:
        raise ValueError("COMMIT_MISMATCH")

    if git(
        root, "status", "--porcelain=v1",
        "-z", "--untracked-files=all",
    ):
        raise ValueError("DIRTY_WORKTREE")


def tracked_blobs(root, commit):

    raw = git(
        root, "ls-tree", "-r", "-z", commit
    )

    result = {}

    for entry in raw.split(b"\0"):

        if not entry:
            continue

        metadata, path = entry.split(b"\t", 1)

        mode, kind, oid = metadata.split()

        if kind != b"blob":
            continue

        if mode not in (b"100644", b"100755"):
            continue

        result[os.fsdecode(path)] = oid.decode()

    return result


def blob_digest(data):

    header = (
        "blob " + str(len(data)) + "\0"
    ).encode()

    return hashlib.sha1(header + data).hexdigest()


def verify_database(path):

    if path.is_symlink() or not path.is_file():
        raise ValueError("INVALID_GRAPH_FILE")

    if path.stat().st_nlink != 1:
        raise ValueError("GRAPH_HARDLINK")

    for suffix in ("-wal", "-shm", "-journal"):

        sidecar = pathlib.Path(str(path) + suffix)

        if sidecar.exists() or sidecar.is_symlink():
            raise ValueError("ACTIVE_GRAPH_SIDECAR")

    return digest_file(path)


def index_inventory(database):

    uri = database.as_uri() + "?mode=ro"

    with sqlite3.connect(uri, uri=True) as db:

        integrity = db.execute(
            "PRAGMA quick_check"
        ).fetchall()

        if integrity != [("ok",)]:
            raise ValueError("GRAPH_INTEGRITY_FAILURE")

        return dict(db.execute(
            "SELECT path, sha256 FROM files"
        ))


def retrieve(root, database, commit, queries,
             max_bytes=65536, radius=12):

    root = pathlib.Path(root).resolve()

    database = pathlib.Path(
        os.path.abspath(database)
    )

    verify_git(root, commit)
    verify_identity(root, database)

    graph_sha256 = verify_database(database)

    tracked = tracked_blobs(root, commit)

    with tempfile.TemporaryDirectory(
        prefix="max-context-snapshot-"
    ) as directory:

        snapshot = (
            pathlib.Path(directory) / "graph.sqlite"
        )

        shutil.copyfile(database, snapshot)

        os.chmod(snapshot, 0o400)

        if digest_file(snapshot) != graph_sha256:
            raise ValueError("GRAPH_COPY_DRIFT")

        if verify_database(database) != graph_sha256:
            raise ValueError("GRAPH_DRIFT")

        verify_identity(root, snapshot)

        inventory = index_inventory(snapshot)

        outside = set(inventory) - set(tracked)

        if outside:
            raise ValueError("INDEX_OUTSIDE_TRACKED_SOURCE")

        result = unified(
            root,
            snapshot,
            queries,
            max_bytes=max_bytes,
            radius=radius,
        )

        if not result["source_verified"]:
            raise ValueError("UNVERIFIED_SOURCE")

        if not result["index_exhausted"]:
            raise ValueError("INDEX_NOT_EXHAUSTED")

        if not result["complete"]:
            raise ValueError("INCOMPLETE_CONTEXT")

        verified = {}

        for page in result["pages"]:

            for record in page["records"]:

                path = record["path"]
                digest = record["sha256"]

                if path not in tracked:
                    raise ValueError("UNTRACKED_CONTEXT")

                if inventory.get(path) != digest:
                    raise ValueError("INDEX_HASH_MISMATCH")

                if path in verified:

                    if verified[path] != digest:
                        raise ValueError("SOURCE_DRIFT")

                    continue

                data = source_bytes(root, path)

                if sha256(data) != digest:
                    raise ValueError("STALE_INDEX")

                if blob_digest(data) != tracked[path]:
                    raise ValueError("GIT_BLOB_MISMATCH")

                verified[path] = digest

        verify_git(root, commit)

        if verify_database(database) != graph_sha256:
            raise ValueError("GRAPH_DRIFT")

        if digest_file(snapshot) != graph_sha256:
            raise ValueError("SNAPSHOT_DRIFT")

        for path, digest in verified.items():

            if sha256(
                source_bytes(root, path)
            ) != digest:
                raise ValueError("SOURCE_DRIFT")

        payload = encoded(result["pages"])

        if isinstance(payload, str):
            payload = payload.encode("utf-8")

        context_sha256 = hashlib.sha256(
            payload
        ).hexdigest()

        return {
            "commit": commit,
            "graph_sha256": graph_sha256,
            "context_sha256": context_sha256,
            "tracked_files": len(tracked),
            "indexed_files": len(inventory),
            "verified_context_files": len(verified),
            "source_hashes": verified,
            "snapshot_verified": True,
            "indexed_query_complete": True,
            "semantic_completeness_verified": False,
            "external_transfer_authorized": False,
            "context": result,
        }
