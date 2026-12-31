"""Plan host provisioning without modifying host packages."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from universal_host_preflight import inventory, evaluate

SOURCE = Path(__file__).resolve().parents[1]
NODE_ROOT = Path("/opt/max-ai-runtime-v050/node")
NODE_VERSION = "v24.24.0"
NPM_VERSION = "11.21.3"

ENV = {
    "PATH": (
        str(NODE_ROOT / "bin")
        + ":/usr/sbin:/usr/bin:/sbin:/bin"
    ),
    "LC_ALL": "C",
    "PYTHONDONTWRITEBYTECODE": "1",
}


def _probe(command, timeout=60):
    try:
        p = subprocess.run(
            command,
            env=ENV,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "ok": p.returncode == 0,
            "output": p.stdout.strip(),
        }
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "output": ""}



def probe(command, timeout=60):
    from node_manifest_verify import ready

    executable = str(command[0])

    if executable in (
        str(NODE_ROOT / "bin/node"),
        str(NODE_ROOT / "bin/npm"),
    ):
        if not ready(NODE_ROOT):
            return {
                "ok": False,
                "output": "NODE_RUNTIME_INTEGRITY_FAILED",
            }

    return _probe(command, timeout)



def build_plan(host, node_ok, browser_ok, agent_ok):
    actions = []

    if host["blockers"]:
        status = "BLOCKED"
    else:
        if host["apt_candidates"]:
            actions.append({
                "action": "REVIEW_SYSTEM_PACKAGES",
                "packages": host["apt_candidates"],
                "approval_required": True,
            })

        if not node_ok:
            actions.append({
                "action": "PREPARE_PINNED_NODE",
                "version": NODE_VERSION,
                "npm_version": NPM_VERSION,
                "verified_artifact_required": True,
            })

        if not browser_ok:
            actions.append({
                "action": "PREPARE_BROWSER_RUNTIME",
                "playwright": "1.66.0",
                "chromium_revision": "1259",
                "system_changes_require_approval": True,
            })

        if not agent_ok:
            actions.append({
                "action": "PREPARE_AI_RUNTIME",
                "provider": "antigravity",
                "version": "1.6.4",
                "verified_artifact_required": True,
            })

        status = (
            "PROVISION_PENDING"
            if actions or host["missing_commands"]
            else "RUNTIME_INVENTORY_PASS"
        )

    return {
        "status": status,
        "host": host,
        "node_ready": node_ok,
        "browser_files_ready": browser_ok,
        "agent_runtime_ready": agent_ok,
        "actions": actions,
        "host_modified": False,
        "execution_authorized": False,
        "production_release_authorized": False,
        "independent_host_acceptance_required": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plan", action="store_true", required=True
    )
    parser.parse_args()

    host = evaluate(inventory())

    node_ok = browser_ok = agent_ok = False

    if not host["blockers"]:
        node = probe([
            str(NODE_ROOT / "bin/node"), "--version"
        ])

        npm = probe([
            str(NODE_ROOT / "bin/npm"), "--version"
        ])

        node_ok = (
            node["ok"] and npm["ok"]
            and node["output"] == NODE_VERSION
            and npm["output"] == NPM_VERSION
        )

        if node_ok:
            browser = probe([
                str(SOURCE / "bin/max-browser-provision"),
                "--check",
            ])

            browser_ok = (
                browser["ok"]
                and "BROWSER_RUNTIME_FILES=PASS"
                in browser["output"].splitlines()
            )

        agent = probe([
            sys.executable, "-I", "-B",
            str(SOURCE / "lib/agent_runtime_host.py"),
            "status",
        ])

        if agent["ok"]:
            try:
                result = json.loads(agent["output"])
                agent_ok = (
                    result["runtime"]["provider"]
                    == "antigravity"
                    and result["runtime"]["version"]
                    == "1.6.4"
                    and result["execution_authorized"] is False
                )
            except (ValueError, KeyError, TypeError):
                agent_ok = False

    result = build_plan(
        host, node_ok, browser_ok, agent_ok
    )

    print(json.dumps(result, sort_keys=True))

    return {
        "RUNTIME_INVENTORY_PASS": 0,
        "PROVISION_PENDING": 3,
        "BLOCKED": 4,
    }[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
