#!/usr/bin/env bash
set -Eeuo pipefail

HERE=$(cd "$(dirname "$0")/.." && pwd)
C="$HERE/bin/max-context"
O="$HERE/bin/max-project-context"

T=$(mktemp -d)
trap 'rm -rf -- "$T"' EXIT

git init -q "$T/repo"
git -C "$T/repo" config user.name QA
git -C "$T/repo" config user.email qa@example.invalid

mkdir -p "$T/repo/custom" "$T/repo/vendor"

printf 'custom source\n' > "$T/repo/custom/a.txt"
printf 'vendor source\n' > "$T/repo/vendor/b.txt"

git -C "$T/repo" add .
git -C "$T/repo" commit -qm initial

"$C" init "$T/context"

"$C" handoff "$T/context" \
    --repo "$T/repo" \
    --scope core \
    --output "$T/legacy.zip"

printf 'Project bootstrap V1\n' \
    > "$T/context/00_BOOTSTRAP.txt"

export MAX_PROJECT_CONTEXT_ROOT="$T/operations"

CFG="$MAX_PROJECT_CONTEXT_ROOT/config/demo"
mkdir -p "$CFG"

printf '%s\n' "$T/repo" > "$CFG/repo"
printf '%s\n' "$T/context" > "$CFG/context"

printf '{"custom":["custom"],"third_party":["vendor"]}\n' \
    > "$CFG/groups.json"

"$O" list | grep -Fx demo
"$O" status demo

printf 'QA=PASS\n' > "$T/evidence"

"$O" checkpoint demo synthetic "$T/evidence"

for scope in core custom full; do
    "$O" export demo "$scope"
    PACKAGE=$("$O" latest demo "$scope")
    cp "$PACKAGE" "$T/$scope.zip"
done

python3 - "$T" <<'PY'
import json
import sys
import zipfile
from pathlib import Path

p = Path(sys.argv[1])
name = "context/00_BOOTSTRAP.txt"

with zipfile.ZipFile(p / "legacy.zip") as z:
    assert "BOOTSTRAP.txt" in z.namelist()
    assert name not in z.namelist()

for scope, count in [("core",0),("custom",1),("full",2)]:
    with zipfile.ZipFile(p / (scope + ".zip")) as z:
        assert z.namelist().count(name) == 1
        assert z.read(name) == b"Project bootstrap V1\n"
        assert "BOOTSTRAP.txt" in z.namelist()
        assert name in json.loads(z.read("SHA256.json"))
        assert len(json.loads(z.read("SOURCE_INDEX.json"))) == count

print("BOOTSTRAP_SCOPE_REGRESSION=PASS")
PY

printf 'Project bootstrap V2\n' \
    > "$T/context/00_BOOTSTRAP.txt"

"$O" export demo core
NEW=$("$O" latest demo core)

"$C" delta "$NEW" \
    --previous "$T/core.zip" \
    --output "$T/delta.zip"

"$C" apply "$T/delta.zip" \
    --previous "$T/core.zip" \
    --output "$T/restored.zip"

"$C" validate "$T/restored.zip"

python3 - "$NEW" "$T/restored.zip" <<'PY'
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as a, \
     zipfile.ZipFile(sys.argv[2]) as b:
    assert set(a.namelist()) == set(b.namelist())
    assert all(a.read(n) == b.read(n) for n in a.namelist())

print("BOOTSTRAP_DELTA_RESTORE=PASS")
PY

printf 'token = "synthetic-secret-test"\n' \
    > "$T/context/00_BOOTSTRAP.txt"

if "$O" export demo core; then
    echo "SECRET_REJECTION=FAIL"
    exit 1
fi

test "$("$O" latest demo core)" = "$NEW"

echo "SECRET_REJECTION=PASS"
echo "LATEST_POINTER_PROTECTION=PASS"

printf 'dirty\n' > "$T/repo/custom/a.txt"

if "$O" export demo core; then
    echo "DIRTY_WORKTREE_REJECTION=FAIL"
    exit 1
fi

echo "DIRTY_WORKTREE_REJECTION=PASS"
echo "CONTEXT_BOOTSTRAP_E2E=PASS"
