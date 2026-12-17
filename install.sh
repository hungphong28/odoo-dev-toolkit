#!/usr/bin/env bash
set -Eeuo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
[[ $EUID == 0 ]]
for c in git gh bash python3; do command -v "$c" >/dev/null || { echo "MISSING=$c"; exit 1; }; done
gh auth status --hostname github.com >/dev/null 2>&1 || { echo GITHUB_AUTH=BLOCKED; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,9)'
for p in bin/max-workspace bin/max-project-context bin/max-browser-provision; do bash -n "$HERE/$p"; done
python3 - "$HERE" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1]); files=[p/'bin/max-context',p/'bin/max-browser-qa',*sorted((p/'lib').glob('*.py'))]
for f in files: compile(f.read_text(),str(f),'exec')
PY
# Browser packages are provisioned once per VPS, separately from toolkit install.
for p in runner.cjs policy.cjs; do if command -v node >/dev/null; then node --check "$HERE/browser/$p"; fi; done
LIB=/usr/local/lib/max-odoo-toolkit
install -d -m 0755 "$LIB/browser"
for f in "$HERE"/lib/context_*.py; do install -m 0644 "$f" "$LIB/"; done
for f in runner.cjs policy.cjs package.json package-lock.json; do install -m 0644 "$HERE/browser/$f" "$LIB/browser/"; done
for c in max-workspace max-context max-project-context max-browser-qa max-browser-provision; do install -m 0755 "$HERE/bin/$c" /usr/local/bin/; cmp "$HERE/bin/$c" "/usr/local/bin/$c"; done
install -d -m 0755 /usr/local/share/max-odoo-toolkit/prompts
for p in "$HERE"/prompts/*.txt; do install -m 0644 "$p" /usr/local/share/max-odoo-toolkit/prompts/; done
echo INSTALL=PASS
