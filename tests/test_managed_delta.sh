#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

TOOL="$HERE/bin/max-project-context"
ENGINE="$HERE/bin/max-context"

TMP=$(mktemp -d /tmp/max-delta-qa.XXXXXXXX)

trap 'rm -rf -- "$TMP"' EXIT

export MAX_PROJECT_CONTEXT_ROOT="$TMP/context"

ROOT="$MAX_PROJECT_CONTEXT_ROOT"

mkdir -p "$ROOT"

for project in alpha beta; do
    REPO="$TMP/$project-dev/source/$project"
    CTX="$ROOT/$project"

    mkdir -p "$REPO"

    git init -q -b main "$REPO"

    git -C "$REPO" config user.name "Toolkit QA"
    git -C "$REPO" config user.email "qa@example.invalid"

    echo "initial source" > "$REPO/source.txt"

    git -C "$REPO" add source.txt
    git -C "$REPO" commit -qm "Initial"

    "$ENGINE" init "$CTX"

    for file in "$CTX"/*.txt; do
        echo "Verified synthetic context" > "$file"
    done

    echo "Synthetic bootstrap" > "$CTX/00_BOOTSTRAP.txt"

    GROUPS_FILE="$TMP/$project-groups.json"

    echo '{"custom":["source.txt"]}' > "$GROUPS_FILE"

    "$TOOL" register "$project" \
        --repo "$REPO" \
        --context "$CTX" \
        --groups "$GROUPS_FILE"

    "$TOOL" register "$project" \
        --repo "$REPO" \
        --context "$CTX" \
        --groups "$GROUPS_FILE"

    "$TOOL" export "$project" custom
done

echo "UNIFIED_REGISTRATION=PASS"

ALPHA=$("$TOOL" latest alpha custom)
BETA=$("$TOOL" latest beta custom)

"$TOOL" pin alpha "$ALPHA"

echo "Context update 2" \
    >> "$ROOT/alpha/PROJECT_PROFILE.txt"

"$TOOL" export alpha custom

SECOND=$("$TOOL" latest alpha custom)

"$TOOL" delta alpha "$ALPHA" "$SECOND"

"$TOOL" unpin alpha "$ALPHA"

echo "Context update 3" \
    >> "$ROOT/alpha/PROJECT_PROFILE.txt"

"$TOOL" export alpha custom

THIRD=$("$TOOL" latest alpha custom)

test -f "$ALPHA"
test ! -e "$SECOND"
test -f "$THIRD"
test -f "$BETA"

echo "MANAGED_DELTA_BASE_RETAINED=PASS"

DELTA=$(find "$ROOT/deltas/alpha" \
    -type f \
    -name 'ALPHA_CONTEXT_DELTA.zip')

test -f "$DELTA"

"$ENGINE" validate "$DELTA"

"$TOOL" cleanup-all --dry-run
"$TOOL" cleanup-all

test -f "$ALPHA"
test -f "$THIRD"
test -f "$BETA"
test -f "$DELTA"

echo "MULTIPROJECT_CLEANUP=PASS"

"$TOOL" discover --root "$TMP" \
    > "$TMP/discovered.txt"

grep -Fx "$TMP/alpha-dev/source/alpha" \
    "$TMP/discovered.txt"

grep -Fx "$TMP/beta-dev/source/beta" \
    "$TMP/discovered.txt"

echo "UNIFIED_DISCOVERY=PASS"
echo "MANAGED_DELTA_E2E=PASS"
