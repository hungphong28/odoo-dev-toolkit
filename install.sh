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


# P10_CONTEXT_LIBRARY_INSTALL

P10_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
P10_LIB=/usr/local/lib/max-odoo-toolkit

install -d -m 0755 "$P10_LIB"

for module in \
    context_lifecycle.py \
    context_operations.py \
    context_cli.py \
    context_registry.py \
    context_delta.py
do
    install -m 0644 \
        "$P10_ROOT/lib/$module" \
        "$P10_LIB/$module"

    cmp \
        "$P10_ROOT/lib/$module" \
        "$P10_LIB/$module"
done

echo "CONTEXT_LIBRARY_INSTALL=PASS"
