"""Fail-closed continuity planning; never grants execution authority."""
from native_execution_v050 import decide_continuation

def next_step(provider, failure, states, *, approval_state, checkpoint_verified, active_job=False, released=False, attempted=(), retry_count=0):
    if approval_state not in ('NONE','RESERVED','RUNNING','FINISHED'):
        raise ValueError('approval state')
    if active_job:
        return {'action':'WAIT_ACTIVE_JOB','execution_authorized':False}
    if approval_state=='RUNNING' or (released and approval_state!='FINISHED'):
        return {'action':'RECONCILE_SIDE_EFFECTS','execution_authorized':False}
    if failure in ('SECURITY_DENIED','PERMISSION_DENIED','DATA_INTEGRITY_ERROR','QA_FAILED','AUTH_REQUIRED','SUCCESS','CONTEXT_LIMIT'):
        result=decide_continuation(provider,failure,{},checkpoint_verified=checkpoint_verified)
    elif approval_state=='RESERVED':
        # Active reservation cannot be replaced by another provider.
        result={'action':'RECONCILE_RESERVATION'}
    else:
        result=decide_continuation(provider,failure,states,attempted=attempted,checkpoint_verified=checkpoint_verified,retry_count=retry_count)
    return dict(result,execution_authorized=False)
