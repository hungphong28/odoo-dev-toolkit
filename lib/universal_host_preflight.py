"""Read-only host compatibility and dependency inventory."""

import argparse
import json
import os
import platform
import shutil
import sqlite3
import sys
from pathlib import Path

MIN_DISK_MB = 4096
MIN_MEMORY_MB = 1024

BASE_COMMANDS = (
    "git", "curl", "tar", "sha256sum",
    "flock", "runuser", "sudo", "ip",
    "systemctl", "systemd-run", "setpriv",
    "useradd", "ldd",
)

RUNTIME_COMMANDS = (
    "bwrap", "node", "npm", "fc-match",
)

PACKAGE_MAP = {
    "git": "git",
    "curl": "curl",
    "tar": "tar",
    "sha256sum": "coreutils",
    "flock": "util-linux",
    "runuser": "util-linux",
    "sudo": "sudo",
    "ip": "iproute2",
    "systemctl": "systemd",
    "systemd-run": "systemd",
    "setpriv": "util-linux",
    "useradd": "passwd",
    "ldd": "libc-bin",
    "bwrap": "bubblewrap",
    "fc-match": "fontconfig",
}


def os_release():
    result = {}
    for line in Path("/etc/os-release").read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            result[key] = value.strip("\"'")
    return result


def memory_mb():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    raise RuntimeError("MEMORY_INVENTORY_UNAVAILABLE")


def sqlite_fts5_available():
    try:
        with sqlite3.connect(":memory:") as db:
            db.execute(
                "CREATE VIRTUAL TABLE probe USING fts5(content)"
            )
            db.execute(
                "INSERT INTO probe VALUES (?)",
                ("max toolkit",),
            )
            result = db.execute(
                "SELECT count(*) FROM probe "
                "WHERE probe MATCH 'toolkit'"
            ).fetchone()
            return result == (1,)
    except sqlite3.Error:
        return False


def evaluate(info):
    blockers = []
    pending = []

    if info["uid"] != 0:
        blockers.append("ROOT_REQUIRED")

    if info["os_id"] not in ("ubuntu", "debian"):
        blockers.append("UNSUPPORTED_OS")

    if info["architecture"] != "x86_64":
        blockers.append("UNSUPPORTED_ARCHITECTURE")

    if tuple(info["python"]) < (3, 10):
        blockers.append("PYTHON_310_REQUIRED")

    if not info["systemd"]:
        blockers.append("SYSTEMD_REQUIRED")

    if not info["sqlite_fts5"]:
        blockers.append("SQLITE_FTS5_REQUIRED")

    if info["disk_available_mb"] < MIN_DISK_MB:
        blockers.append("INSUFFICIENT_DISK")

    if info["memory_available_mb"] < MIN_MEMORY_MB:
        blockers.append("INSUFFICIENT_MEMORY")

    for name in BASE_COMMANDS + RUNTIME_COMMANDS:
        if not info["commands"].get(name):
            pending.append(name)

    packages = sorted({
        PACKAGE_MAP[name]
        for name in pending
        if name in PACKAGE_MAP
    })

    return {
        "status": (
            "BLOCKED" if blockers else
            "DEPENDENCIES_PENDING" if pending else
            "PREFLIGHT_PASS"
        ),
        "blockers": blockers,
        "missing_commands": pending,
        "apt_candidates": packages,
        "portable_node_required": (
            "node" in pending or "npm" in pending
        ),
        "host_modified": False,
        "execution_authorized": False,
    }


def inventory():
    release = os_release()
    paths = (
        "/opt/max-ai-runtime-v050/node/bin:"
        "/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    )

    return {
        "uid": os.geteuid(),
        "os_id": release.get("ID", ""),
        "os_version": release.get("VERSION_ID", ""),
        "architecture": platform.machine(),
        "python": list(sys.version_info[:2]),
        "systemd": Path("/run/systemd/system").is_dir(),
        "sqlite_fts5": sqlite_fts5_available(),
        "disk_available_mb": (
            shutil.disk_usage("/opt").free // 1048576
        ),
        "memory_available_mb": memory_mb(),
        "commands": {
            name: bool(shutil.which(name, path=paths))
            for name in BASE_COMMANDS + RUNTIME_COMMANDS
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    info = inventory()
    result = evaluate(info)
    print(json.dumps({
        "inventory": info,
        **result,
    }, sort_keys=True))
    return {
        "PREFLIGHT_PASS": 0,
        "DEPENDENCIES_PENDING": 3,
        "BLOCKED": 4,
    }[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
