#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

TOOL="$HERE/bin/max-project-context"
ENGINE="$HERE/bin/max-context"

TMP=$(mktemp -d /tmp/max-lifecycle-cli.XXXXXXXX)

trap 'rm -rf -- "$TMP"' EXIT

export MAX_PROJECT_CONTEXT_ROOT="$TMP/context-root"

ROOT="$MAX_PROJECT_CONTEXT_ROOT"
REPO="$TMP/repo"
CTX="$ROOT/alpha"
CFG="$ROOT/config/alpha"

mkdir -p "$CFG"

git init -q -b main "$REPO"

git -C "$REPO" config user.name "Toolkit QA"
git -C "$REPO" config user.email "qa@example.invalid"

echo "source version 1" > "$REPO/source.txt"

git -C "$REPO" add source.txt
git -C "$REPO" commit -qm "Initial source"

"$ENGINE" init "$CTX"

for file in "$CTX"/*.txt; do
    echo "Verified synthetic QA context" > "$file"
done

echo "Synthetic bootstrap" > "$CTX/00_BOOTSTRAP.txt"

printf '%s\n' "$REPO" > "$CFG/repo"
printf '%s\n' "$CTX" > "$CFG/context"

printf '%s\n' \
    '{"custom":["source.txt"]}' \
    > "$CFG/groups.json"

echo "===== FIRST EXPORT ====="

"$TOOL" export alpha custom

FIRST=$("$TOOL" latest alpha custom)

test -f "$FIRST"

echo "===== PIN AND SECOND EXPORT ====="

"$TOOL" pin alpha "$FIRST"

"$TOOL" export alpha custom

SECOND=$("$TOOL" latest alpha custom)

test "$FIRST" != "$SECOND"
test -f "$FIRST"
test -f "$SECOND"

echo "CLI_PIN_RETENTION=PASS"

echo "===== FAILED EXPORT ====="

cp "$CFG/groups.json" "$TMP/groups.backup"

printf 'invalid-json\n' > "$CFG/groups.json"

if "$TOOL" export alpha custom; then
    echo "FAIL: invalid export accepted"
    exit 1
fi

mv "$TMP/groups.backup" "$CFG/groups.json"

test "$("$TOOL" latest alpha custom)" = "$SECOND"
test -f "$FIRST"
test -f "$SECOND"

echo "CLI_FAILED_EXPORT_PROTECTION=PASS"

echo "===== UNPIN AND THIRD EXPORT ====="

"$TOOL" unpin alpha "$FIRST"

# Change context to ensure a different archive checksum.
echo "Updated synthetic context" \
    >> "$CTX/PROJECT_PROFILE.txt"

"$TOOL" export alpha custom

THIRD=$("$TOOL" latest alpha custom)

test -f "$THIRD"
test ! -e "$FIRST"
test ! -e "$SECOND"

echo "CLI_AUTOMATIC_RETENTION=PASS"

echo "===== OTHER SCOPE ====="

"$TOOL" export alpha core

CORE=$("$TOOL" latest alpha core)

test -f "$CORE"
test -f "$THIRD"

echo "CLI_SCOPE_ISOLATION=PASS"

echo "===== DELTA BASE PROTECTION ====="

"$TOOL" protect-base alpha "$THIRD"

echo "Another synthetic context update" \
    >> "$CTX/PROJECT_PROFILE.txt"

"$TOOL" export alpha custom

FOURTH=$("$TOOL" latest alpha custom)

test -f "$THIRD"
test -f "$FOURTH"

echo "CLI_DELTA_BASE_PROTECTION=PASS"

echo "===== STORAGE AND CLEANUP ====="

"$TOOL" storage alpha

"$TOOL" cleanup alpha --dry-run
"$TOOL" cleanup alpha

test -f "$CORE"
test -f "$THIRD"
test -f "$FOURTH"

"$ENGINE" validate "$CORE"
"$ENGINE" validate "$FOURTH"

echo "CLI_LIFECYCLE_E2E=PASS"
