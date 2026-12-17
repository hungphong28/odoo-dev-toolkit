#!/usr/bin/env bash
set -Eeuo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
C="$HERE/bin/max-context"
T=$(mktemp -d)
trap 'rm -rf -- "$T"' EXIT
git init -q "$T/repo"
git -C "$T/repo" config user.name QA
git -C "$T/repo" config user.email qa@example.invalid
mkdir -p "$T/repo/custom" "$T/repo/vendor"
printf 'hello\n' > "$T/repo/custom/a.txt"
printf 'vendor\n' > "$T/repo/vendor/b.txt"
git -C "$T/repo" add .
git -C "$T/repo" commit -qm initial
printf '{"custom":["custom"],"third_party":["vendor"]}' > "$T/groups.json"
"$C" init "$T/context"
printf 'QA=PASS\n' > "$T/evidence"
"$C" checkpoint "$T/context" --repo "$T/repo" --phase synthetic --evidence "$T/evidence"
for scope in core custom full; do
 "$C" handoff "$T/context" --repo "$T/repo" --groups "$T/groups.json" --scope "$scope" --output "$T/$scope.zip"
 "$C" validate "$T/$scope.zip"
done
python3 - "$T" <<'PYQA'
import json,sys,zipfile
from pathlib import Path
for scope,n in [('core',0),('custom',1),('full',2)]:
 with zipfile.ZipFile(Path(sys.argv[1])/(scope+'.zip')) as z:
  rows=json.loads(z.read('SOURCE_INDEX.json'))
  assert len(rows)==n
  if scope=='custom': assert rows[0][0]=='custom/a.txt'
PYQA
printf 'changed\n' > "$T/repo/custom/a.txt"
git -C "$T/repo" commit -qam change
"$C" handoff "$T/context" --repo "$T/repo" --groups "$T/groups.json" --output "$T/new.zip"
"$C" delta "$T/new.zip" --previous "$T/full.zip" --output "$T/delta.zip"
"$C" apply "$T/delta.zip" --previous "$T/full.zip" --output "$T/restored.zip"
"$C" validate "$T/restored.zip"
python3 - "$T" <<'PYQA'
import sys,zipfile
from pathlib import Path
p=Path(sys.argv[1])
with zipfile.ZipFile(p/'new.zip') as a, zipfile.ZipFile(p/'restored.zip') as b:
 assert set(a.namelist())==set(b.namelist())
 assert all(a.read(n)==b.read(n) for n in a.namelist())
PYQA
echo CONTEXT_E2E=PASS
