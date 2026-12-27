import json, fcntl, os
from pathlib import Path
from task_continuity import TaskStore, evidence_hash
from native_approval_v050 import fingerprint
from native_continuity_controller_v050 import project_continuation

def reconcile(store, root, job, expected_revision, lock_path='/run/max-ai-handoff.lock'):
    """Read-only native reconciliation; never grants execution or marks a gate PASS."""
    def result(action):
        return dict(action=action, execution_authorized=False, automatic_retry=False)
    with open(lock_path,'a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return result('WAIT_ACTIVE_JOB')
        state=store.read()
        if state['revision']!=expected_revision: return result('STOP_STALE_REVISION')
        item=state.get('jobs',{}).get(job)
        if not item or item['state']!='STARTED': return result('STOP_JOB_NOT_STARTED')
        try:
            provider=item['provider']
            if provider not in ('codex','claude','antigravity'): return result('STOP_SCOPE_DRIFT')
            root=Path(root); path=root/provider/'scope.json'
            evidence_hash(path)
            scope=json.loads(path.read_text())
            if (scope['task'],scope['provider'],fingerprint(scope)) != (state['task'],provider,state['scope']) or job!=fingerprint(scope): return result('STOP_SCOPE_DRIFT')
            return project_continuation(root,scope)
        except (OSError,ValueError,KeyError,TypeError): return result('RECONCILE_SIDE_EFFECTS')
