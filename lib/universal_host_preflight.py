"""Read-only host compatibility and dependency inventory."""

import argparse
import json
import os
import platform
import shutil
import sqlite3
import subprocess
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



# Browser runtime dependency alternatives across Ubuntu/Debian.
# Resolve only packages available from configured APT repositories.
BROWSER_PACKAGE_GROUPS = (
    ("libatk1.0-0t64", "libatk1.0-0"),
    ("libatk-bridge2.0-0t64", "libatk-bridge2.0-0"),
    ("libxcomposite1",),
    ("libxdamage1",),
    ("libxfixes3",),
    ("libxrandr2",),
    ("libgbm1",),
    ("libasound2t64", "libasound2"),
    ("libatspi2.0-0t64", "libatspi2.0-0"),
    ("libnss3",),
    ("libnspr4",),
    ("libx11-6",),
    ("libxcb1",),
    ("libxext6",),
    ("libxkbcommon0",),
    ("libcups2t64", "libcups2"),
    ("libdbus-1-3",),
    ("fontconfig",),
    ("fonts-dejavu-core",),
    ("fonts-liberation",),
    ("ca-certificates",),
    ("xz-utils",),
)

BROWSER_ALLOWED_PACKAGES = frozenset(
    package
    for group in BROWSER_PACKAGE_GROUPS
    for package in group
) | {"apparmor"}

APT_ENV = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
    "LC_ALL": "C",
}


def browser_dependency_plan(
    installed, available, apparmor_required=False,
):
    groups = list(BROWSER_PACKAGE_GROUPS)

    if apparmor_required:
        groups.append(("apparmor",))

    missing = []
    unresolved = []

    for group in groups:
        if any(name in installed for name in group):
            continue

        candidate = next(
            (name for name in group if name in available),
            None,
        )

        if candidate is None:
            unresolved.append(group[0])
        else:
            missing.append(candidate)

    return {
        "packages": sorted(set(missing)),
        "unresolved": sorted(set(unresolved)),
    }


def browser_dependency_inventory():
    result = subprocess.run(
        [
            "/usr/bin/dpkg-query", "-W",
            "-f=${binary:Package}\\t${db:Status-Status}\\n",
        ],
        env=APT_ENV,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )

    installed = set()

    for line in result.stdout.splitlines():
        name, status = line.split("\t", 1)

        if status == "installed":
            if ":" not in name or name.endswith(":amd64"):
                installed.add(name.split(":", 1)[0])

    restriction = Path(
        "/proc/sys/kernel/"
        "apparmor_restrict_unprivileged_userns"
    )

    apparmor_required = (
        restriction.exists()
        and restriction.read_text().strip() == "1"
    )

    groups = list(BROWSER_PACKAGE_GROUPS)

    if apparmor_required:
        groups.append(("apparmor",))

    needed = sorted({
        name
        for group in groups
        if not any(p in installed for p in group)
        for name in group
    })

    available = set()

    if needed:
        result = subprocess.run(
            ["/usr/bin/apt-cache", "policy", *needed],
            env=APT_ENV,
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )

        current = None

        for line in result.stdout.splitlines():
            if line and not line[0].isspace():
                current = line.rstrip(":").split(":", 1)[0]

            elif line.strip().startswith("Candidate:"):
                version = line.split(":", 1)[1].strip()

                if current in needed and version != "(none)":
                    available.add(current)

    return browser_dependency_plan(
        installed, available, apparmor_required
    )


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

    browser = info.get(
        "browser_dependencies",
        {"packages": [], "unresolved": []},
    )

    packages = sorted(
        set(packages) | set(browser["packages"])
    )

    if browser["unresolved"]:
        blockers.append(
            "BROWSER_DEPENDENCIES_UNAVAILABLE"
        )

    return {
        "status": (
            "BLOCKED" if blockers else
            "DEPENDENCIES_PENDING"
            if pending or packages else
            "PREFLIGHT_PASS"
        ),
        "browser_dependencies": browser,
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
        "browser_dependencies": browser_dependency_inventory(),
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
