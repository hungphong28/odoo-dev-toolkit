"""Read-only host preflight. Never grants execution or launches a provider."""
import os
import shutil
from pathlib import Path
from agent_execution_contract import digest


def inspect(contract):
    request = contract['request']
    if digest(request) != contract['request_sha256'] or contract.get('execution_authorized') is not False:
        raise ValueError('INVALID_CONTRACT')
    provider = request['provider']
    if provider not in ('claude', 'gemini', 'antigravity'):
        raise ValueError('UNSUPPORTED_PROVIDER')
    workspace = Path(request['workspace'])
    blockers = []
    if os.geteuid() == 0:
        blockers.append('ROOT_RUNTIME')
    if not workspace.is_dir() or workspace.resolve() != workspace or workspace == Path('/'):
        blockers.append('INVALID_WORKSPACE')
    if not shutil.which('agy' if provider == 'antigravity' else provider):
        blockers.append('PROVIDER_NOT_FOUND')
    if not shutil.which('bwrap'):
        blockers.append('SANDBOX_TOOL_NOT_FOUND')
    if any(os.path.exists(p) and os.access(p, os.W_OK) for p in ('/var/run/docker.sock', '/run/docker.sock')):
        blockers.append('DOCKER_SOCKET_ACCESS')
    return {'request_sha256': contract['request_sha256'], 'host_blockers': blockers,
            'status': 'BLOCKED' if blockers else 'WAIT_SANDBOX_AND_APPROVAL',
            'execution_authorized': False, 'sandbox_verified': False,
            'subscription_verified': False}
