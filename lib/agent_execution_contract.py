"""Bind an execution request to an explicit, independently approved contract.
This module does not launch a provider or attest sandbox isolation.
"""
import hashlib
import json
import re
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def prepare(provider, workspace, revision, task_id, prompt_sha256, skill_ids):
    if provider not in ('claude', 'gemini', 'antigravity'):
        raise ValueError('UNSUPPORTED_PROVIDER')
    if type(revision) is not int or revision < 0:
        raise ValueError('INVALID_REVISION')
    if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', task_id):
        raise ValueError('INVALID_TASK')
    if not isinstance(prompt_sha256, str) or not re.fullmatch(r'[a-f0-9]{64}', prompt_sha256):
        raise ValueError('INVALID_PROMPT_HASH')
    if not isinstance(skill_ids, list) or any(not isinstance(s, str) or not re.fullmatch(r'max-[a-z0-9-]+', s) for s in skill_ids):
        raise ValueError('INVALID_SKILLS')
    path = Path(workspace)
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir() or path == Path('/'):
        raise ValueError('INVALID_WORKSPACE')
    request = dict(provider=provider, workspace=str(path), revision=revision, task_id=task_id,
                   prompt_sha256=prompt_sha256, skills=sorted(set(skill_ids)),
                   required_controls=['non_root', 'isolated_workspace', 'no_docker_socket', 'no_prod_access', 'subscription_only', 'approved_egress', 'bounded_runtime'])
    return dict(request=request, request_sha256=digest(request), execution_authorized=False,
                status='WAIT_INDEPENDENT_APPROVAL_AND_SANDBOX_VERIFICATION')
