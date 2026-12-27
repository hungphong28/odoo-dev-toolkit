"""Read-only project authentication recovery decision; never grants execution."""
import hashlib,json
from pathlib import Path

def authentication_decision(result, final_state, *, release_verified=False, active_job=False, authentication_verified=False, retry_approved=False, recovered=False):
    def decision(action):
        return dict(action=action,execution_authorized=False,automatic_retry=False)
    if active_job: return decision('WAIT_ACTIVE_JOB')
    if recovered: return decision('CONTINUE_NEXT_GATE')
    if not release_verified: return decision('RECONCILE_SIDE_EFFECTS')
    if not isinstance(result,dict) or not isinstance(final_state,dict): return decision('RECONCILE_SIDE_EFFECTS')
    usage=result.get('usage',{})
    keys=('input_tokens','output_tokens','cache_creation_input_tokens','cache_read_input_tokens')
    if (result.get('type')=='result' and result.get('is_error') is True
        and result.get('result')=='Failed to authenticate. API Error: 401 OAuth access token has expired. Re-authenticate to continue.'
        and isinstance(usage,dict) and all(type(usage.get(k)) is int and usage[k]==0 for k in keys)
        and final_state.get('Running') is False and final_state.get('Status')=='exited'
        and final_state.get('ExitCode')==1 and final_state.get('OOMKilled') is False):
        if not authentication_verified: return decision('WAIT_AUTHENTICATION')
        if not retry_approved: return decision('WAIT_RETRY_APPROVAL')
        return decision('RECONCILE_AND_PREPARE_NEW_GRANT')
    return decision('RECONCILE_SIDE_EFFECTS')
