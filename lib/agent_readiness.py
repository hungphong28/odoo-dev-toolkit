"""Combine actual local preflight and offline probe without granting execution."""
from agent_execution_preflight import inspect
from agent_sandbox_probe import probe


def assess(contract):
    host = inspect(contract)
    sandbox = None if host['host_blockers'] else probe()
    blockers = list(host['host_blockers'])
    if sandbox is not None and sandbox['status'] != 'PROBE_PASS':
        blockers.append(sandbox['reason'])
    return {'request_sha256': host['request_sha256'], 'host': host,
            'offline_probe': sandbox, 'blockers': blockers,
            'status': 'BLOCKED' if blockers else 'WAIT_LIVE_SECURITY_VERIFICATION',
            'execution_authorized': False,
            'pending_controls': ['approved_egress', 'subscription_verification',
                                 'live_sandbox_verification', 'independent_approval']}
