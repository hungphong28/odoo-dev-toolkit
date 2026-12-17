#!/usr/bin/env bash
set -Eeuo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bash -n "$HERE/bin/max-workspace"
install -m 755 "$HERE/bin/max-workspace" \
    /usr/local/bin/max-workspace
command -v python3 >/dev/null
python3 -c 'import sys; assert sys.version_info >= (3, 9)'
python3 -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' "$HERE/bin/max-context"
install -m 755 "$HERE/bin/max-context" /usr/local/bin/max-context
bash -n "$HERE/bin/max-project-context"
install -m 755 "$HERE/bin/max-project-context" /usr/local/bin/max-project-context
echo "INSTALL=PASS"
