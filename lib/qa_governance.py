"""Read-only QA reporting and fail-closed governance. No grant issuance."""
import hashlib
import json
import re
import tarfile
from pathlib import Path

STATES = {"PASS", "FAIL", "BLOCKED", "PENDING"}
REQUIRED = (
    "baseline_regression", "sandbox_offline",
    "claude_controlled_synthetic", "antigravity_controlled_synthetic",
    "odoo_source_context", "task_planning", "local_recovery",
    "project_runner_fixture", "persistent_approval", "process_interruption",
    "live_project_runner", "odoo_database_registry_qa",
)
COUNTS = ("regression_groups", "reported_regression_tests", "additional_adapter_tests")
EVIDENCE_KEYS = {"regression_sha256", "adapter_log_sha256", "claude_result_sha256", "antigravity_diagnostic_sha256", "context_gate_manifest_sha256", "project_runner_manifest_sha256"}
AUTHORITY = ("release_authorized", "production_ready", "live_project_execution_authorized")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def load(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("INVALID_EVIDENCE_FILE")
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("EVIDENCE_SIZE_LIMIT")
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError("DUPLICATE_JSON_KEY")
            result[k] = v
        return result
    def nonfinite(value):
        raise ValueError("NONFINITE_JSON")
    return json.loads(path.read_bytes(), object_pairs_hook=unique, parse_constant=nonfinite)

def verify_source(root, manifest):
    root = Path(root)
    if root.is_symlink() or not root.is_dir() or not isinstance(manifest,dict) or not manifest:
        raise ValueError("INVALID_SOURCE_MANIFEST")
    actual = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            raise ValueError("SOURCE_SYMLINK_DENIED")
        if p.is_file():
            if not p.stat().st_nlink == 1:
                raise ValueError("SOURCE_HARDLINK_DENIED")
            actual[rel] = digest(p.read_bytes())
        elif not p.is_dir():
            raise ValueError("INVALID_SOURCE_ENTRY")
    if actual != manifest:
        raise ValueError("SOURCE_MANIFEST_DRIFT")
    return len(actual)

def evaluate(acceptance):
    if not isinstance(acceptance,dict) or any(acceptance.get(k) is not False for k in AUTHORITY):
        raise ValueError("UNEXPECTED_AUTHORITY")
    gates = acceptance.get("gates")
    if not isinstance(gates,dict) or set(gates) != set(REQUIRED) | set(COUNTS):
        raise ValueError("INVALID_GATE_SET")
    if any(type(gates[k]) is not str or gates[k] not in STATES for k in REQUIRED):
        raise ValueError("INVALID_GATE_STATUS")
    if any(type(gates[k]) is not int or gates[k] < 0 for k in COUNTS):
        raise ValueError("INVALID_TEST_COUNT")
    if gates["baseline_regression"] == "PASS" and (
        gates["regression_groups"] == 0 or gates["reported_regression_tests"] == 0
    ):
        raise ValueError("EMPTY_REGRESSION_PASS")
    blockers = {k:gates[k] for k in REQUIRED if gates[k] != "PASS"}
    return {
        "decision":"BLOCKED" if blockers else "WAIT_PM_APPROVAL",
        "blockers":blockers,
        "gates":{k:gates[k] for k in REQUIRED},
        "reported_regression_tests":gates["reported_regression_tests"],
        "regression_groups":gates["regression_groups"],
        "additional_adapter_tests":gates["additional_adapter_tests"],
        "evidence_class":"CHECKPOINT_INTEGRITY_ONLY",
        "execution_authorized":False,
        "release_authorized":False,
        "automatic_paid_api_fallback":False,
        "approval_inherited":False,
    }

def verify_evidence(acceptance, paths):
    hashes=acceptance.get("evidence")
    if not isinstance(hashes,dict) or set(hashes)!=EVIDENCE_KEYS or set(paths)!=EVIDENCE_KEYS:
        raise ValueError("EVIDENCE_SET_MISMATCH")
    for key,expected in hashes.items():
        p=Path(paths[key])
        if (not isinstance(expected,str) or not re.fullmatch(r"[a-f0-9]{64}",expected)
                or p.is_symlink() or not p.is_file()
                or p.stat().st_size > 32*1024*1024
                or digest(p.read_bytes())!=expected):
            raise ValueError("EVIDENCE_DRIFT:"+key)
    return len(hashes)

def verify_archive_metadata(checkpoint,archive):
    checkpoint=Path(checkpoint)
    with tarfile.open(archive,"r:gz") as t:
        for name in ("acceptance.json","source-manifest.json"):
            matches=[m for m in t.getmembers() if m.name==name]
            if len(matches)!=1 or not matches[0].isfile() or matches[0].size>8*1024*1024:
                raise ValueError("INVALID_ARCHIVE_METADATA")
            if t.extractfile(matches[0]).read()!=(checkpoint/name).read_bytes():
                raise ValueError("ARCHIVE_METADATA_DRIFT")

def report(checkpoint,archive,evidence_paths):
    checkpoint=Path(checkpoint)
    verify_archive_metadata(checkpoint,archive)
    acceptance=load(checkpoint/"acceptance.json")
    manifest=load(checkpoint/"source-manifest.json")
    result=evaluate(acceptance)
    result["verified_evidence_files"]=verify_evidence(acceptance,evidence_paths)
    result["verified_source_files"]=verify_source(checkpoint/"source",manifest)
    result["acceptance_sha256"]=digest((checkpoint/"acceptance.json").read_bytes())
    result["source_manifest_sha256"]=digest((checkpoint/"source-manifest.json").read_bytes())
    return result

def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkpoint",type=Path)
    p.add_argument("--archive",required=True,type=Path)
    p.add_argument("--evidence",action="append",required=True)
    a=p.parse_args()
    paths={}
    for item in a.evidence:
        key,sep,path=item.partition("=")
        if not sep or not path or key in paths:
            p.error("invalid or duplicate evidence mapping")
        paths[key]=path
    r=report(a.checkpoint,a.archive,paths)
    print(json.dumps(r,sort_keys=True,indent=2))
    return 2 if r["decision"]=="BLOCKED" else 0

if __name__=="__main__":
    raise SystemExit(main())
