"""Read-only integrated acceptance; never launches providers or grants approval."""
import argparse
import json
from agent_execution_contract import prepare
from agent_readiness import assess
from odoo_runtime_evidence import plan_from_source


def acceptance(workspace, source, tags, risk, size):
    plan = plan_from_source(source, tags, risk, size)
    providers = {}
    for provider in ('claude', 'antigravity'):
        contract = prepare(provider, workspace, 0, 'acceptance-probe', '0'*64, [])
        providers[provider] = assess(contract)
    return {'plan': plan, 'providers': providers, 'status': 'BLOCKED' if any(p['blockers'] for p in providers.values()) else 'WAIT_LIVE_SECURITY_VERIFICATION', 'execution_authorized': False, 'live_provider_verified': False, 'runtime_verified': False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', required=True)
    p.add_argument('--source', required=True)
    p.add_argument('--tag', action='append', required=True)
    p.add_argument('--risk', required=True)
    p.add_argument('--size', required=True)
    a = p.parse_args()
    result = acceptance(a.workspace, a.source, a.tag, a.risk, a.size)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 2

if __name__ == '__main__':
    raise SystemExit(main())
