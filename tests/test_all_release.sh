#!/usr/bin/env bash
set -Eeuo pipefail
export PYTHONDONTWRITEBYTECODE=1 LC_ALL=C GIT_TERMINAL_PROMPT=0
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/lib:$PWD/tests${PYTHONPATH:+:$PYTHONPATH}"
python3 tests/run_release_tests.py "$@"
