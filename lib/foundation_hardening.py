"""Read-only policy metadata and deterministic skill selection; not a sandbox."""
import argparse
import json
import re
from pathlib import Path
import knowledge_v050 as base

ROOT = Path(__file__).resolve().parents[1]

def read(root, name):
    p = root / name
    if p.is_symlink() or not p.is_file() or p.stat().st_size > 1024 * 1024:
        raise ValueError("unsafe metadata")
    return json.loads(p.read_text(encoding="utf-8"))

def validate(root=ROOT):
    sources = base.load(root)["sources"]
    ids = {s["id"] for s in sources}
    for s in sources:
        if not re.fullmatch(r"https://github.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", s["url"]):
            raise ValueError("invalid repository URL")
        if s["revision"] is not None or any(s[k] != "pending" for k in ("license_review", "security_review", "benchmark")):
            raise ValueError("candidate review must remain pending")
    observations = read(root, "knowledge/provenance.json")
    if observations["schema"] != 1:
        raise ValueError("provenance schema")
    seen = set()
    for o in observations["observations"]:
        key = (o["id"], o["path"])
        if key in seen or o["id"] not in ids or not re.fullmatch(r"[0-9a-f]{40}", o["blob"]) or o["approval"] != "pending" or o["level"] != "document-reviewed":
            raise ValueError("invalid observation")
        seen.add(key)
    skills = {s["name"]: s for s in base.discover(root)}
    policy = read(root, "standards/task-skills.json")
    if policy["schema"] != 1 or set(policy["always"]) != {"max-security-approval", "max-evidence-verification"}:
        raise ValueError("mandatory skills missing")
    for names in [policy["always"], *policy["tasks"].values()]:
        if not isinstance(names, list) or len(names) != len(set(names)) or not set(names) <= skills.keys():
            raise ValueError("invalid skill mapping")
    return skills, policy, len(seen)

def select(task, provider, root=ROOT):
    if provider not in ("codex", "claude", "gemini"):
        raise ValueError("unknown provider")
    skills, policy, _ = validate(root)
    if task not in policy["tasks"]:
        raise ValueError("unknown task")
    return [skills[n] for n in dict.fromkeys(policy["always"] + policy["tasks"][task])]

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["validate", "select"])
    p.add_argument("--task")
    p.add_argument("--provider")
    a = p.parse_args()
    print(json.dumps({"validation": "PASS", "observations": validate()[2]} if a.command == "validate" else select(a.task, a.provider), indent=2))
