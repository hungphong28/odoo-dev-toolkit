"""Verify Node runtime before executing any runtime binary."""

import hashlib
import json
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from node_runtime_integrity import (
    runtime_inventory,
    verify_inventory,
)

SOURCE = Path(__file__).resolve().parents[1]

MANIFEST = (
    SOURCE / "distribution/manifests/node-linux-x64.json"
)

ARTIFACT_SHA256 = (
    "e18f625c59096773a08eabc889e41a9b44"
    "a265478ca3ad36441b66f8216dde17"
)


MANIFEST_SHA256 = "8c0737aeffafae707771b7cb61391975c4cf23f62af115fb68a8c432f324e221"

def verify(root):
    raw = MANIFEST.read_bytes()

    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise ValueError("NODE_MANIFEST_DIGEST_MISMATCH")

    data = json.loads(raw)

    if (
        data["schema"] != 1
        or data["version"] != "24.24.0"
        or data["npm_version"] != "11.21.3"
        or data["architecture"] != "x86_64"
        or data["artifact_sha256"] != ARTIFACT_SHA256
        or len(data["entries"]) != 5888
    ):
        raise ValueError("NODE_MANIFEST_CONTRACT_MISMATCH")

    expected = {
        name: tuple(value)
        for name, value in data["entries"].items()
    }

    actual = runtime_inventory(Path(root))

    verify_inventory(expected, actual)

    return {
        "status": "NODE_MANIFEST_INTEGRITY_PASS",
        "entries": len(actual),
        "runtime_executed": False,
        "execution_authorized": False,
    }


def ready(root):
    try:
        verify(root)
        return True
    except (ValueError, OSError, KeyError, TypeError):
        return False


if __name__ == "__main__":
    print(json.dumps(
        verify(Path(sys.argv[1])),
        sort_keys=True,
    ))
