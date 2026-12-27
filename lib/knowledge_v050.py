"""Read-only candidate registry and skill discovery prototype."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def load(root=ROOT):
    data = json.loads((root / "knowledge/registry.json").read_text())
    if data["schema"] != 1:
        raise ValueError("unsupported schema")
    seen = set()
    for item in data["sources"]:
        if item["id"] in seen or not item["url"].startswith("https://github.com/"):
            raise ValueError("invalid source")
        seen.add(item["id"])
        if item["status"] != "candidate":
            raise ValueError("prototype only permits candidates")
    return data

def discover(root=ROOT):
    result = []
    for path in sorted((root / "skills").glob("*/SKILL.md")):
        match = re.match(r"^---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\n---\n", path.read_text())
        if not match or match[1] != path.parent.name or not 1 <= len(match[1]) <= 64 or not 1 <= len(match[2]) <= 1024 or "--" in match[1] or match[1].startswith("-") or match[1].endswith("-"):
            raise ValueError(f"invalid skill: {path}")
        result.append({"name": match[1], "description": match[2], "path": str(path.relative_to(root))})
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["registry", "skills", "validate"])
    args = parser.parse_args()
    registry, skills = load(), discover()
    print(json.dumps(registry if args.command == "registry" else skills if args.command == "skills" else {"sources": len(registry["sources"]), "skills": len(skills), "validation": "PASS"}, indent=2))
