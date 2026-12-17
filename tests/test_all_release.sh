#!/usr/bin/env bash
set -Eeuo pipefail
export PYTHONDONTWRITEBYTECODE=1 LC_ALL=C GIT_TERMINAL_PROMPT=0
cd "$(dirname "$0")/.."
for t in tests/test_workspace_e2e.sh tests/test_context_e2e.sh tests/test_context_bootstrap.sh tests/test_context_lifecycle.py tests/test_context_operations.py tests/test_context_registry.py tests/test_lifecycle_cli.sh tests/test_managed_delta.sh tests/test_browser_config.py tests/test_browser_policy.cjs; do
 echo "RUN=$t"
 case $t in *.sh) bash "$t";; *.py) python3 "$t";; *.cjs) node --test "$t";; esac
 echo "TEST_PASS=$t"
done
for f in install.sh bin/max-workspace bin/max-project-context bin/max-browser-provision; do bash -n "$f"; done
node --check browser/runner.cjs
python3 -c 'from pathlib import Path; compile(Path("bin/max-browser-qa").read_text(),"bin/max-browser-qa","exec")'
echo RELEASE_REGRESSION=PASS
