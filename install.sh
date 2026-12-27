#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

test "$(id -u)" = 0

export PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1

exec python3 -B "$HERE/lib/versioned_install.py" \
    --source "$HERE" "$@"
