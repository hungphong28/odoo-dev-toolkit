"""Stage, provision, validate, then activate a toolkit release."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys

from pathlib import Path

HERE = Path(__file__).resolve().parent
HEX = re.compile(r"[0-9a-f]{64}\Z")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def run_json(command):
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=3600,
        env={
            "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
            "LC_ALL": "C",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )

    if result.returncode:
        # Report only the internal stage and bounded status.
        print(
            "INSTALLER_SUBPROCESS_FAILED="
            + Path(command[3]).name
            + " EXIT_CODE="
            + str(result.returncode),
            file=sys.stderr,
        )

        try:
            failure = json.loads(result.stdout)
        except (ValueError, TypeError):
            failure = {}

        if isinstance(failure, dict):
            for key in ("status", "error_type", "reason"):
                value = failure.get(key)

                if (
                    isinstance(value, str)
                    and re.fullmatch(
                        r"[A-Za-z0-9_]{1,120}", value
                    )
                ):
                    print(
                        key.upper() + "=" + value,
                        file=sys.stderr,
                    )

        result.check_returncode()

    data = json.loads(result.stdout)

    require(
        isinstance(data, dict),
        "INVALID_INSTALLER_RESULT",
    )

    return data


def install(args, runner=run_json):
    require(
        args.approve_runtime_provision,
        "RUNTIME_PROVISION_APPROVAL_REQUIRED",
    )

    require(
        HEX.fullmatch(args.sha256),
        "INVALID_PACKAGE_DIGEST",
    )

    for artifact, digest in (
        (args.node_artifact, args.node_sha256),
        (args.ai_artifact, args.ai_sha256),
    ):
        require(
            (artifact is None) == (digest is None),
            "INCOMPLETE_RUNTIME_ARTIFACT",
        )

        if digest is not None:
            require(
                HEX.fullmatch(digest),
                "INVALID_RUNTIME_DIGEST",
            )

    base = [
        sys.executable, "-I", "-B",
        str(HERE / "max_toolkit_install.py"),
        "--prefix", str(args.prefix),
    ]

    current = args.prefix / "current"

    previous = (
        os.readlink(current)
        if current.is_symlink()
        else None
    )

    staged = runner(base + [
        "install",
        "--package", str(args.package),
        "--sha256", args.sha256,
        "--stage-only",
    ])

    release = staged["release_id"]

    require(
        HEX.fullmatch(release),
        "INVALID_RELEASE_ID",
    )

    require(
        staged["production_release_authorized"]
        is False,
        "UNEXPECTED_RELEASE_AUTHORIZATION",
    )

    source = (
        args.prefix / "releases"
        / release / "source"
    )

    command = [
        sys.executable, "-I", "-B",
        str(source / "lib/universal_provision.py"),
        "--apply",
        "--approve-runtime-provision",
    ]

    for name, value in (
        ("--node-artifact", args.node_artifact),
        ("--node-sha256", args.node_sha256),
        ("--ai-artifact", args.ai_artifact),
        ("--ai-sha256", args.ai_sha256),
    ):
        if value is not None:
            command.extend([name, str(value)])

    system_approval = getattr(
        args, "approved_system_transaction", None
    )

    independent_qa = getattr(
        args, "independent_host_qa", False
    )

    require(
        (system_approval is not None) == independent_qa,
        "INCOMPLETE_SYSTEM_MAINTENANCE_APPROVAL",
    )

    if system_approval is not None:
        command.extend([
            "--approved-system-transaction",
            str(system_approval),
            "--independent-host-qa",
        ])

    provision = runner(command)

    require(
        provision["status"] == "PROVISION_COMPLETE",
        "RUNTIME_PROVISION_INCOMPLETE",
    )

    require(
        provision["execution_authorized"] is False,
        "UNEXPECTED_EXECUTION_AUTHORIZATION",
    )

    require(
        provision["production_release_authorized"]
        is False,
        "UNEXPECTED_RELEASE_AUTHORIZATION",
    )

    plan = runner([
        sys.executable, "-I", "-B",
        str(source / "lib/universal_provision.py"),
        "--plan",
    ])

    require(
        plan["status"] == "RUNTIME_INVENTORY_PASS"
        and plan["actions"] == [],
        "RUNTIME_ACCEPTANCE_FAILED",
    )

    actual = (
        os.readlink(current)
        if current.is_symlink()
        else None
    )

    require(
        actual == previous,
        "ACTIVE_RELEASE_CHANGED_DURING_PROVISION",
    )

    activated = False

    if not args.stage_only:
        result = runner(base + [
            "activate", "--release", release,
        ])

        require(
            result["release_id"] == release,
            "ACTIVATION_RELEASE_MISMATCH",
        )

        require(
            current.resolve(strict=True) == source,
            "ACTIVATION_POINTER_MISMATCH",
        )

        activated = True

    return {
        "status": "UNIVERSAL_INSTALL_COMPLETE",
        "release_id": release,
        "activated": activated,
        "runtime_inventory": "PASS",
        "completed_actions": provision[
            "completed_actions"
        ],
        "host_packages_changed": provision[
            "host_packages_changed"
        ],
        "execution_authorized": False,
        "production_release_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--prefix", required=True, type=Path
    )

    parser.add_argument(
        "--package", required=True, type=Path
    )

    parser.add_argument(
        "--sha256", required=True
    )

    parser.add_argument(
        "--approve-runtime-provision",
        action="store_true",
    )

    parser.add_argument(
        "--stage-only", action="store_true"
    )

    parser.add_argument(
        "--node-artifact", type=Path
    )

    parser.add_argument("--node-sha256")

    parser.add_argument(
        "--ai-artifact", type=Path
    )

    parser.add_argument("--ai-sha256")

    parser.add_argument(
        "--approved-system-transaction", type=Path
    )

    parser.add_argument(
        "--independent-host-qa",
        action="store_true",
    )

    args = parser.parse_args()

    try:
        require(os.geteuid() == 0, "ROOT_REQUIRED")

        fd = os.open(
            "/run/max-toolkit-distribution.lock",
            os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
            0o600,
        )

        with os.fdopen(fd, "w") as lock:
            fcntl.flock(
                lock,
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

            print(json.dumps(
                install(args),
                sort_keys=True,
            ))

    except (
        ValueError, OSError, KeyError,
        subprocess.SubprocessError,
    ) as exc:
        print(json.dumps({
            "status": "UNIVERSAL_INSTALL_BLOCKED",
            "error_type": type(exc).__name__,
            "execution_authorized": False,
            "production_release_authorized": False,
        }, sort_keys=True))

        return 4

    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
