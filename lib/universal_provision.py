"""Approval-gated runtime provisioning with fail-closed execution."""

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from universal_bootstrap import ENV, SOURCE
from node_manifest_verify import ARTIFACT_SHA256

HEX = re.compile(r"[0-9a-f]{64}\Z")

ALLOWED = {
    "REVIEW_SYSTEM_PACKAGES",
    "PREPARE_PINNED_NODE",
    "PREPARE_BROWSER_RUNTIME",
    "PREPARE_AI_RUNTIME",
}


class ProvisionError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ProvisionError(message)


def read_plan():
    p = subprocess.run(
        [
            sys.executable, "-I", "-B",
            str(SOURCE / "lib/universal_bootstrap.py"),
            "--plan",
        ],
        env=ENV,
        capture_output=True,
        text=True,
        timeout=180,
    )

    require(p.returncode in (0, 3, 4), "PLAN_FAILED")

    result = json.loads(p.stdout)

    require(
        result["execution_authorized"] is False,
        "INVALID_PLAN_AUTHORITY",
    )

    return result


def execute(command):
    subprocess.run(
        command,
        env=ENV,
        check=True,
        timeout=1800,
        stdout=sys.stderr,
    )


def next_action(
    plan, approved, artifact=None, digest=None,
    node_artifact=None, node_digest=None,
    system_approval=None,
    independent_qa=False,
):
    status = plan["status"]

    if status == "BLOCKED":
        raise ProvisionError("HOST_PREFLIGHT_BLOCKED")

    if status == "RUNTIME_INVENTORY_PASS":
        require(not plan["actions"], "INVALID_READY_PLAN")
        return None

    require(
        status == "PROVISION_PENDING",
        "INVALID_PLAN_STATUS",
    )

    actions = plan["actions"]

    require(actions, "UNRESOLVED_DEPENDENCIES")
    require(
        all(a["action"] in ALLOWED for a in actions),
        "UNKNOWN_PROVISION_ACTION",
    )

    require(approved, "PROVISION_APPROVAL_REQUIRED")

    action = actions[0]["action"]

    if action == "REVIEW_SYSTEM_PACKAGES":
        require(
            system_approval is not None
            and independent_qa,
            "SYSTEM_PACKAGE_MAINTENANCE_REQUIRED",
        )

        packages = actions[0]["packages"]

        require(
            isinstance(packages, list) and packages,
            "INVALID_SYSTEM_PACKAGE_REQUEST",
        )

        return [
            sys.executable, "-I", "-B",
            str(SOURCE / "lib/system_dependency_install.py"),
            "apply",
            *packages,
            "--approve-system-maintenance",
            "--approved-transaction",
            str(system_approval),
            "--independent-host-qa",
        ]

    if action == "PREPARE_PINNED_NODE":
        require(
            node_artifact is not None
            and isinstance(node_digest, str)
            and HEX.fullmatch(node_digest),
            "VERIFIED_NODE_INSTALL_REQUIRED",
        )

        require(
            node_digest == ARTIFACT_SHA256,
            "UNAPPROVED_NODE_ARTIFACT",
        )

        return [
            sys.executable, "-I", "-B",
            str(SOURCE / "lib/portable_node_install.py"),
            "--artifact", str(node_artifact),
            "--sha256", node_digest,
            "--install-parent",
            "/opt/max-ai-runtime-v050",
        ]

    if action == "PREPARE_BROWSER_RUNTIME":
        return [
            str(SOURCE / "bin/max-browser-provision"),
            "--prepare",
        ]

    if action == "PREPARE_AI_RUNTIME":
        require(
            artifact is not None
            and isinstance(digest, str)
            and HEX.fullmatch(digest),
            "VERIFIED_AI_ARTIFACT_REQUIRED",
        )

        return [
            sys.executable, "-I", "-B",
            str(SOURCE / "lib/agent_runtime_host.py"),
            "install",
            "--artifact", str(artifact),
            "--sha256", digest,
        ]

    raise ProvisionError("UNKNOWN_PROVISION_ACTION")


def provision(
    planner, runner, approved=False,
    artifact=None, digest=None,
    node_artifact=None, node_digest=None,
    system_approval=None,
    independent_qa=False,
):
    completed = []
    attempted = set()

    for _ in range(len(ALLOWED) + 1):
        plan = planner()

        command = next_action(
            plan, approved, artifact, digest,
            node_artifact, node_digest,
            system_approval, independent_qa,
        )

        if command is None:
            return {
                "status": "PROVISION_COMPLETE",
                "completed_actions": completed,
                "runtime_inventory": "PASS",
                "host_packages_changed": (
                    "REVIEW_SYSTEM_PACKAGES" in completed
                ),
                "execution_authorized": False,
                "production_release_authorized": False,
                "independent_host_acceptance_required": True,
            }

        action = plan["actions"][0]["action"]

        require(
            action not in attempted,
            "PROVISION_NO_PROGRESS",
        )

        attempted.add(action)

        try:
            runner(command)
        except subprocess.CalledProcessError as exc:
            raise ProvisionError(
                action + "_EXECUTION_FAILED"
            ) from exc

        updated = planner()

        require(
            updated["status"] != "BLOCKED",
            "POST_ACTION_PREFLIGHT_BLOCKED",
        )

        require(
            action not in {
                a["action"] for a in updated["actions"]
            },
            "POST_ACTION_VALIDATION_FAILED",
        )

        completed.append(action)

    raise ProvisionError("PROVISION_ACTION_LIMIT")


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    mode = parser.add_mutually_exclusive_group(
        required=True
    )

    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--apply", action="store_true")

    parser.add_argument(
        "--approve-runtime-provision",
        action="store_true",
    )

    parser.add_argument("--ai-artifact", type=Path)
    parser.add_argument("--ai-sha256")
    parser.add_argument("--node-artifact", type=Path)
    parser.add_argument("--node-sha256")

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

        if args.ai_sha256 is not None:
            require(
                HEX.fullmatch(args.ai_sha256),
                "INVALID_AI_ARTIFACT_DIGEST",
            )

            from agent_runtime_host import (
                AGY, PROFILE, profile,
            )

            if AGY.exists() or PROFILE.exists():
                _, runtime = profile()

                require(
                    runtime["sha256"] == args.ai_sha256,
                    "AI_RUNTIME_APPROVED_DIGEST_MISMATCH",
                )

        if args.plan:
            result = read_plan()

        else:
            require(
                args.approve_runtime_provision,
                "PROVISION_APPROVAL_REQUIRED",
            )

            lock = "/run/max-toolkit-provision.lock"

            fd = os.open(
                lock,
                os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
                0o600,
            )

            with os.fdopen(fd, "w") as handle:
                fcntl.flock(
                    handle,
                    fcntl.LOCK_EX | fcntl.LOCK_NB,
                )

                result = provision(
                    read_plan,
                    execute,
                    True,
                    args.ai_artifact,
                    args.ai_sha256,
                    args.node_artifact,
                    args.node_sha256,
                    args.approved_system_transaction,
                    args.independent_host_qa,
                )

        print(json.dumps(result, sort_keys=True))

        return {
            "PROVISION_COMPLETE": 0,
            "RUNTIME_INVENTORY_PASS": 0,
            "PROVISION_PENDING": 3,
            "BLOCKED": 4,
        }[result["status"]]

    except (
        ProvisionError,
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
    ) as exc:
        print(json.dumps({
            "status": "PROVISION_STOPPED",
            "error_type": type(exc).__name__,
            "reason": (
                str(exc)
                if isinstance(exc, ProvisionError)
                else "EXECUTION_OR_VALIDATION_FAILED"
            ),
            "execution_authorized": False,
            "production_release_authorized": False,
        }, sort_keys=True))

        return 4


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
