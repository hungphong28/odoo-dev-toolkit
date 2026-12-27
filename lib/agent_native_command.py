"""Pinned native command construction; no execution or authorization."""
from agent_execution_contract import digest
import hashlib

VERSIONS = {'claude': '2.1.353', 'antigravity': '1.6.4'}
EXECUTABLES = {'claude': '/opt/max-ai-runtime-v050/install/node_modules/.bin/claude', 'antigravity': '/var/lib/max-ai-agent/.local/bin/agy'}

def command(contract, prompt, version, *, timeout=120):
    request = contract['request']
    if digest(request) != contract['request_sha256'] or contract.get('execution_authorized') is not False:
        raise ValueError('INVALID_CONTRACT')
    provider = request['provider']
    if provider not in VERSIONS or version != VERSIONS[provider]:
        raise ValueError('UNVERIFIED_VERSION')
    if not isinstance(prompt, str) or not prompt.strip() or hashlib.sha256(prompt.encode()).hexdigest() != request['prompt_sha256']:
        raise ValueError('PROMPT_MISMATCH')
    if type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError('INVALID_TIMEOUT')
    if provider == 'claude':
        argv = [EXECUTABLES[provider], '--print', '--output-format', 'json', '--permission-mode', 'plan', '--restricted', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--no-session-persistence', '--no-chrome']
    else:
        argv = [EXECUTABLES[provider], '--no-server', '--sandbox', '--mode', 'plan', '--disable-slash-commands', '--output-format', 'json', '--print-timeout', f'{timeout}s', '--print']
    return {'argv': argv, 'stdin': prompt, 'timeout_seconds': timeout, 'execution_authorized': False, 'mode': 'PLAN_ONLY'}
