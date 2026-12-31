"""Install-only executor for independently approved transactions."""

import fcntl
import json
import os
import shlex
import subprocess
import sys
import tempfile

from pathlib import Path

from apt_transaction_guard import (
    compare_transactions,
    pinned_arguments,
)

from system_dependency_install import (
    ENV,
    plan,
    require,
    validate_simulation,
    installed_packages,
)

from apt_transaction_guard import validate_transaction


def versions():
    result = subprocess.run(
        [
            "/usr/bin/dpkg-query",
            "-W",
            "-f=${binary:Package}\\t${Version}\\t${db:Status-Status}\\n",
        ],
        env=ENV,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )

    inventory = {}

    for line in result.stdout.splitlines():
        name, version, status = line.split("\t")

        if status == "installed":
            inventory[name] = version

        elif status not in (
            "not-installed", "config-files"
        ):
            raise ValueError("DPKG_STATE_NOT_CLEAN")

    return inventory


def verify_postcondition(before, after, approved):
    for name, version in before.items():
        require(
            after.get(name) == version,
            "EXISTING_PACKAGE_CHANGED",
        )

    added = {
        name: version
        for name, version in after.items()
        if name not in before
    }

    compare_transactions(approved, added)


def pinned_command(approved, simulate):
    return [
        "/usr/bin/apt-get",
        "-s" if simulate else "-y",
        "--no-install-recommends",
        "--no-upgrade",
        "--no-remove",
        "install",
        *pinned_arguments(approved),
    ]


def execute(packages, approved, *,
            maintenance=False,
            independent_qa=False):

    require(os.geteuid() == 0, "ROOT_REQUIRED")

    require(
        maintenance,
        "SYSTEM_MAINTENANCE_APPROVAL_REQUIRED",
    )

    fd = os.open(
        "/run/max-toolkit-apt.lock",
        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
        0o600,
    )

    with os.fdopen(fd, "w") as lock:
        fcntl.flock(
            lock,
            fcntl.LOCK_EX | fcntl.LOCK_NB,
        )

        current = plan(packages)

        compare_transactions(
            approved, current["transaction"]
        )

        if not approved:
            return {
                "status": "APT_EXECUTION_NOOP",
                "host_packages_changed": False,
            }

        require(
            independent_qa,
            "PACKAGE_CHANGE_REQUIRES_INDEPENDENT_HOST_QA",
        )

        before = versions()

        simulation = subprocess.run(
            pinned_command(approved, True),
            env=ENV,
            capture_output=True,
            text=True,
            check=True,
            timeout=120,
        )

        observed = validate_transaction(
            simulation.stdout,
            validate_simulation(simulation.stdout),
            installed_packages(),
        )

        compare_transactions(approved, observed)

        with tempfile.TemporaryDirectory(
            prefix="max-apt-", dir="/opt"
        ) as directory:

            approval = Path(directory) / "approved.json"

            approval.write_text(
                json.dumps(approved, sort_keys=True)
            )

            approval.chmod(0o600)

            guard = Path(__file__).with_name(
                "apt_dpkg_guard.py"
            )

            guard_command = shlex.join([
                sys.executable,
                "-I", "-B",
                str(guard),
                "--approved", str(approval),
            ])

            hook_path = Path(directory) / "hook"

            hook_path.write_text(
                "#!/bin/sh\nexec " + guard_command + "\n"
            )

            hook_path.chmod(0o700)

            hook = str(hook_path)

            command = pinned_command(
                approved, False
            )

            command[2:2] = [
                "-o",
                "DPkg::Pre-Install-Pkgs::=" + hook,
                "-o",
                "DPkg::Tools::Options::"
                + hook + "::Version=2",
            ]

            subprocess.run(
                command,
                env=ENV,
                check=True,
                timeout=1800,
                stdout=sys.stderr,
            )

        verify_postcondition(
            before, versions(), approved
        )

        return {
            "status": "APT_EXECUTION_PASS",
            "host_packages_changed": True,
        }
