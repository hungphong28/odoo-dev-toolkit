#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

HERE=$(cd "$(dirname "$0")" && pwd)
PREFIX=${MAX_TOOLKIT_PREFIX:-/opt/max-odoo-toolkit}

if [[ ${1:-} == --help ]]; then
    cat <<'HELP'
MAX Odoo Toolkit Distribution Candidate

Usage:
  install.sh
  install.sh --stage-only
  install.sh --provision --approve-runtime-provision
  install.sh --with-runtime ARTIFACT SHA256

Optional:
  MAX_TOOLKIT_PREFIX=/opt/max-toolkit-distribution-qa.NAME

This candidate does not authorize production release.
HELP
    exit 0
fi

test "$(id -u)" = 0

if [[ ${1:-} == --provision ]]; then
    shift

    (
        cd "$HERE"
        sha256sum -c package.sha256 >&2
    )

    HASH=$(awk 'NR==1 {print $1}' "$HERE/package.sha256")

    exec python3 -I -B "$HERE/provision_install.py" \
        --prefix "$PREFIX" \
        --package "$HERE/toolkit.tar.gz" \
        --sha256 "$HASH" "$@"
fi

STAGE=()

if [[ ${1:-} == --stage-only ]]; then
    test "$#" = 1
    STAGE=(--stage-only)
    shift
fi

if [[ $# -ne 0 ]]; then
    test "$#" = 3
    test "$1" = --with-runtime
    for cmd in sudo runuser ip systemd-run systemctl bwrap setpriv; do
        command -v "$cmd" >/dev/null
    done
fi

(
    cd "$HERE"
    sha256sum -c package.sha256 >&2
)

HASH=$(awk 'NR==1 {print $1}' "$HERE/package.sha256")

python3 -I -B "$HERE/max_toolkit_install.py" \
    --prefix "$PREFIX" install \
    --package "$HERE/toolkit.tar.gz" \
    --sha256 "$HASH" "${STAGE[@]}"

if [[ $# -eq 3 ]]; then
    python3 -I -B "$HERE/max_toolkit_install.py" \
        --prefix "$PREFIX" status

    python3 -I -B "$PREFIX/current/lib/agent_runtime_host.py" \
        install --artifact "$2" --sha256 "$3"
fi
