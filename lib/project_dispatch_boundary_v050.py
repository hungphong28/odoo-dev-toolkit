"""Offline project dispatch rehearsal; never releases a provider or source."""
import hashlib
from project_execution_contract_v050 import verify_plan
from secure_context_bundle import digest


def prepare_scope(plan, expected_plan_sha256, binding, expected_binding_sha256,
                  context_args, criteria, max_prompt_bytes=524288):
    verify_plan(plan, expected_plan_sha256, binding, expected_binding_sha256,
                context_args, criteria, max_prompt_bytes=max_prompt_bytes)
    body = plan['body']
    prompt = context_args[0]['prompt']
    if hashlib.sha256(prompt.encode('utf-8')).hexdigest() != body['prompt_sha256']:
        raise ValueError('PROMPT_DRIFT')
    scope = {k: body[k] for k in ('project', 'task', 'provider', 'commit',
             'bundle_sha256', 'prompt_sha256', 'runner_sha256', 'acceptance_sha256')}
    scope.update(mode='PROJECT_DISPATCH_REHEARSAL', plan_sha256=expected_plan_sha256,
                 boundary_sha256=hashlib.sha256(open_source()).hexdigest())
    return {'scope': scope, 'scope_sha256': digest(scope),
            'execution_authorized': False, 'external_transfer_authorized': False}


def open_source():
    from pathlib import Path
    return Path(__file__).read_bytes()


def rehearse(plan, expected_plan_sha256, binding, expected_binding_sha256,
             context_args, criteria, expected_scope_sha256, response,
             max_prompt_bytes=524288):
    scope = prepare_scope(plan, expected_plan_sha256, binding, expected_binding_sha256,
                          context_args, criteria, max_prompt_bytes)
    if scope['scope_sha256'] != expected_scope_sha256:
        raise ValueError('DISPATCH_SCOPE_DRIFT')
    if not isinstance(response, str) or not response.strip():
        raise ValueError('INVALID_FIXTURE_RESPONSE')
    raw = response.encode('utf-8')
    if len(raw) > 524288:
        raise ValueError('FIXTURE_RESPONSE_TOO_LARGE')
    return {'scope_sha256': expected_scope_sha256,
            'response_sha256': hashlib.sha256(raw).hexdigest(),
            'status': 'REVIEW_REQUIRED', 'business_acceptance_verified': False,
            'provider_invoked': False, 'approval_reserved': False,
            'execution_authorized': False, 'external_transfer_authorized': False}
