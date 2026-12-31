"""Explicitly approved, install-only APT maintenance."""

import argparse
import json
import os
import re
import subprocess
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from universal_host_preflight import (
    PACKAGE_MAP, BROWSER_ALLOWED_PACKAGES,
)
from apt_transaction_guard import (
    validate_transaction,
    pinned_arguments,
)

ALLOWED = frozenset(PACKAGE_MAP.values()) | BROWSER_ALLOWED_PACKAGES | {
    "fonts-liberation",
    "fonts-dejavu-core",
    "apparmor",
    "ca-certificates",
    "xz-utils",
}

ENV = {
    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
    "LC_ALL": "C",
    "DEBIAN_FRONTEND": "noninteractive",
    "NEEDRESTART_MODE": "l",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def command(packages, simulate=True):
    require(bool(packages), "EMPTY_PACKAGE_REQUEST")
    require(
        all(p in ALLOWED for p in packages),
        "PACKAGE_NOT_ALLOWED",
    )

    args = ["/usr/bin/apt-get"]

    if simulate:
        args.append("-s")
    else:
        args.append("-y")

    return args + [
        "--no-install-recommends",
        "--no-upgrade",
        "--no-remove",
        "install",
        *sorted(set(packages)),
    ]


def validate_simulation(output):
    require(
        not re.search(r"^Remv\s", output, re.M),
        "PACKAGE_REMOVAL_DENIED",
    )

    require(
        not re.search(
            r"^Inst\s+\S+\s+\[",
            output,
            re.M,
        ),
        "PACKAGE_UPGRADE_DENIED",
    )

    summary = re.search(
        r"^(\d+) upgraded, (\d+) newly installed, "
        r"(\d+) to remove",
        output,
        re.M,
    )

    require(summary is not None, "APT_SUMMARY_MISSING")

    upgraded, installed, removed = map(
        int, summary.groups()
    )

    require(upgraded == 0, "PACKAGE_UPGRADE_DENIED")
    require(removed == 0, "PACKAGE_REMOVAL_DENIED")

    return {
        "upgraded": upgraded,
        "newly_installed": installed,
        "removed": removed,
    }


def installed_packages():
    p = subprocess.run(
        [
            "/usr/bin/dpkg-query",
            "-W",
            "-f=${binary:Package}\\t${db:Status-Status}\\n",
        ],
        env=ENV,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )

    result = set()

    for line in p.stdout.splitlines():
        name, status = line.split("\t", 1)

        if status == "installed":
            result.add(name)
        elif status not in (
            "not-installed", "config-files"
        ):
            raise ValueError("DPKG_STATE_NOT_CLEAN")

    return result


def plan(packages):
    p = subprocess.run(
        command(packages),
        env=ENV,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )

    summary = validate_simulation(p.stdout)

    inventory = validate_transaction(
        p.stdout,
        summary,
        installed_packages(),
    )

    return {
        **summary,
        "transaction": inventory,
        "pinned_arguments": pinned_arguments(
            inventory
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "mode", choices=("plan", "apply")
    )

    parser.add_argument("packages", nargs="+")
    parser.add_argument(
        "--approve-system-maintenance",
        action="store_true",
    )

    parser.add_argument(
        "--approved-transaction", type=Path
    )

    parser.add_argument(
        "--independent-host-qa",
        action="store_true",
    )

    args = parser.parse_args()

    require(os.geteuid() == 0, "ROOT_REQUIRED")

    if args.mode == "apply":
        require(
            args.approve_system_maintenance,
            "SYSTEM_MAINTENANCE_APPROVAL_REQUIRED",
        )

    result = plan(args.packages)

    # Package-changing transactions remain isolated
    # from customer runtime hosts until clean-host QA.
    changed = False

    if args.mode == "apply" and result["newly_installed"]:
        require(
            args.independent_host_qa,
            "PACKAGE_CHANGE_REQUIRES_INDEPENDENT_HOST_QA",
        )

        require(
            args.approved_transaction is not None,
            "APPROVED_TRANSACTION_REQUIRED",
        )

        from apt_executor import execute

        approved = json.loads(
            args.approved_transaction.read_text()
        )

        executed = execute(
            args.packages,
            approved,
            maintenance=args.approve_system_maintenance,
            independent_qa=args.independent_host_qa,
        )

        changed = executed["host_packages_changed"]

    print(json.dumps({
        "status": "APT_PLAN_PASS",
        "packages": sorted(set(args.packages)),
        **result,
        "host_packages_changed": changed,
        "execution_authorized": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
