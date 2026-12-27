"""Project integration of existing durable authority, approval and journal.
Offline fixture transport only; never launches a native provider.
"""
import hashlib
import json
from pathlib import Path
from native_approval_v050 import fingerprint
from secure_context_bundle import digest
from project_execution_contract_v050 import verify_plan


def scope_for(plan, expected, binding, binding_hash, args, criteria):
    verify_plan(plan, expected, binding, binding_hash, args, criteria)
    b = plan['body']
    return dict(task='project-'+digest([b['project'], b['task']]), provider=b['provider'],
                bundle_sha256=b['bundle_sha256'], runner_sha256=b['runner_sha256'],
                prompt_sha256=b['prompt_sha256'], plan_sha256=expected,
                mode='PROJECT_FIXTURE_ONLY', integration_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


def run_fixture(authority, store, journal, key, scope, expected_scope, plan_args, response):
    actual = scope_for(*plan_args)
    if scope != actual or fingerprint(actual) != expected_scope:
        raise ValueError('PROJECT_SCOPE_DRIFT')
    if not isinstance(response,str) or not response.strip() or len(response.encode()) > 524288:
        raise ValueError('INVALID_FIXTURE_RESPONSE')
    a = expected_scope
    # Claim only after verification. Journal insertion precedes any reservation.
    authority.claim(key, scope)
    with journal.db:
        journal.db.execute('insert into attempts values (?,?,?,?,null)',(a,scope['task'],scope['provider'],'STARTED'))
    store.reserve(a,scope)
    store.start(a,scope)
    result = dict(scope_sha256=a,response_sha256=hashlib.sha256(response.encode()).hexdigest(),
                  status='REVIEW_REQUIRED',business_acceptance_verified=False,provider_invoked=False,
                  external_transfer_authorized=False,execution_authorized=False)
    store.finish(a,digest(result))
    with journal.db:
        journal.db.execute("update attempts set state='FINISHED',result=? where id=? and state='STARTED'",(json.dumps(result,sort_keys=True),a))
    return result


def status(store,journal,scope):
    a=fingerprint(scope)
    rows=journal.status(scope['task'])
    if not rows: return 'NOT_STARTED'
    if any(r['state']=='STARTED' for r in rows): return 'RECONCILE_SIDE_EFFECTS'
    matches=[r for r in rows if r['id']==a]
    if len(matches)!=1: return 'STOP_SCOPE_DRIFT'
    try:
        result=json.loads(matches[0]['result']); approval=store.status(a)
        if approval['state']!='FINISHED' or approval['evidence_sha256']!=digest(result): return 'RECONCILE_SIDE_EFFECTS'
        if result['status']!='REVIEW_REQUIRED' or result['business_acceptance_verified'] is not False: return 'RECONCILE_SIDE_EFFECTS'
    except (ValueError,TypeError,KeyError): return 'RECONCILE_SIDE_EFFECTS'
    return 'REVIEW_REQUIRED'
