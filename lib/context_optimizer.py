"""Bounded, source-verified context and terminal summaries."""

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

from source_graph import context, readonly, engine_revision

MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_LOG_BYTES = 32 * 1024 * 1024

IMPORTANT = re.compile(
    r"error|fail|traceback|exception|warning|"
    r"critical|denied|fatal|assertion|"
    r"stop_on_fail|pass\b",
    re.IGNORECASE,
)


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_regular(path, limit):
    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )

    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())

        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Not a regular file")

        if info.st_nlink != 1:
            raise ValueError("Hardlinked file rejected")

        if info.st_size > limit:
            raise ValueError("File exceeds size limit")

        data = stream.read(limit + 1)

        if len(data) > limit:
            raise ValueError("File exceeds size limit")

        return data


def source_bytes(root, relative):
    root = Path(root).resolve(strict=True)
    rel = PurePosixPath(relative)

    if (
        rel.is_absolute()
        or not rel.parts
        or ".." in rel.parts
    ):
        raise ValueError("Unsafe source path")

    current = root

    for part in rel.parts:
        current = current / part

        if current.is_symlink():
            raise ValueError("Source symlink rejected")

    resolved = current.resolve(strict=True)

    if root not in resolved.parents:
        raise ValueError("Source outside project")

    return read_regular(resolved, MAX_SOURCE_BYTES)


def verify_identity(root, database):
    root = Path(root).resolve(strict=True)
    db = readonly(database)

    try:
        meta = dict(
            db.execute(
                "SELECT key,value FROM metadata"
            ).fetchall()
        )
    finally:
        db.close()

    if meta.get("root") != str(root):
        raise ValueError("Index root mismatch")

    if meta.get("engine") != engine_revision():
        raise ValueError("Index engine revision mismatch")


def source_pack(
    root,
    database,
    query,
    max_bytes=16000,
    radius=12,
):
    if not 1024 <= max_bytes <= 200000:
        raise ValueError("Invalid byte budget")

    if not 0 <= radius <= 100:
        raise ValueError("Invalid source radius")

    verify_identity(root, database)

    candidates = context(
        database,
        query,
        max_bytes=200000,
    )

    result = {
        "query": query,
        "static_only": True,
        "source_verified": True,
        "truncated": candidates["truncated"],
        "records": [],
    }

    if len(encoded(result)) > max_bytes:
        raise ValueError("Query exceeds budget")

    cached = {}
    seen = set()

    for item in candidates["records"]:
        relative = item["path"]
        expected = item["sha256"]

        if relative not in cached:
            data = source_bytes(root, relative)

            if sha256(data) != expected:
                raise ValueError(
                    "STALE_INDEX: " + relative
                )

            cached[relative] = (
                expected,
                data.decode("utf-8-sig").splitlines(),
            )

        actual, lines = cached[relative]

        if actual != expected:
            raise ValueError("Inconsistent index digest")

        line = item["line"]

        if line is None:
            start = 1
            end = min(len(lines), 2 * radius + 1)
            location = "file_preview"
        else:
            if not 1 <= line <= len(lines):
                raise ValueError("Invalid symbol location")

            start = max(1, line - radius)
            end = min(len(lines), line + radius)
            location = "symbol_window"

        key = (relative, start, end)

        if key in seen:
            continue

        seen.add(key)

        record = {
            "addon": item["addon"],
            "path": relative,
            "kind": item["kind"],
            "name": item["name"],
            "sha256": expected,
            "location": location,
            "start_line": start,
            "end_line": end,
            "source": "\n".join(
                lines[start - 1:end]
            ),
        }

        result["records"].append(record)

        if len(encoded(result)) > max_bytes:
            result["records"].pop()
            result["truncated"] = True
            break

    return result


def summarize_log(path, exit_code, max_bytes=8000):
    if not 1024 <= max_bytes <= 200000:
        raise ValueError("Invalid log budget")

    if not 0 <= exit_code <= 255:
        raise ValueError("Invalid exit code")

    data = read_regular(path, MAX_LOG_BYTES)

    lines = data.decode(
        "utf-8", errors="replace"
    ).splitlines()

    selected = set()

    for i, line in enumerate(lines):
        if IMPORTANT.search(line):
            selected.update(
                range(
                    max(0, i - 2),
                    min(len(lines), i + 5),
                )
            )

    selected.update(range(min(5, len(lines))))

    selected.update(
        range(max(0, len(lines) - 10), len(lines))
    )

    result = {
        "raw_sha256": sha256(data),
        "raw_bytes": len(data),
        "raw_lines": len(lines),
        "exit_code": exit_code,
        "truncated": False,
        "omitted_lines": len(lines),
        "raw_log_required": True,
        "records": [],
    }

    for i in sorted(selected):
        result["records"].append({
            "line": i + 1,
            "text": lines[i],
        })

        if len(encoded(result)) > max_bytes - 64:
            result["records"].pop()
            result["truncated"] = True
            break

    result["omitted_lines"] = (
        len(lines) - len(result["records"])
    )

    if result["omitted_lines"]:
        result["truncated"] = True

    if len(encoded(result)) > max_bytes:
        raise ValueError("Summary exceeds budget")

    return result


def benchmark_log(path, exit_code, max_bytes=8000):
    result = summarize_log(
        path, exit_code, max_bytes
    )

    original = result["raw_bytes"]
    optimized = len(encoded(result))

    reduction = (
        round(
            100 * (1 - optimized / original),
            2,
        )
        if original else None
    )

    return {
        "raw_bytes": original,
        "summary_bytes": optimized,
        "byte_reduction_percent": reduction,
        "actual_model_tokens_measured": False,
        "exit_code": exit_code,
        "raw_log_required": True,
    }


def main():
    parser = argparse.ArgumentParser()

    commands = parser.add_subparsers(
        dest="command", required=True
    )

    pack = commands.add_parser("pack")
    pack.add_argument("source")
    pack.add_argument("database")
    pack.add_argument("query")
    pack.add_argument(
        "--max-bytes", type=int, default=16000
    )
    pack.add_argument(
        "--radius", type=int, default=12
    )

    for name in ("log", "benchmark-log"):
        cmd = commands.add_parser(name)
        cmd.add_argument("path")
        cmd.add_argument(
            "--exit-code", type=int, required=True
        )
        cmd.add_argument(
            "--max-bytes", type=int, default=8000
        )

    args = parser.parse_args()

    if args.command == "pack":
        result = source_pack(
            args.source,
            args.database,
            args.query,
            args.max_bytes,
            args.radius,
        )
    elif args.command == "log":
        result = summarize_log(
            args.path,
            args.exit_code,
            args.max_bytes,
        )
    else:
        result = benchmark_log(
            args.path,
            args.exit_code,
            args.max_bytes,
        )

    print(encoded(result).decode("utf-8"))


if __name__ == "__main__":
    main()
