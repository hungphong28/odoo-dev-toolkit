"""Recover a completed synthetic native job, without granting execution."""
import argparse, fcntl, json, os
from pathlib import Path
from task_continuity import TaskStore, evidence_hash
from native_approval_v050 import fingerprint
from native_continuity_controller_v050 import project_continuation
from project_cli_v050 import put

def recover(store, root, job, revision, receipt, lock_path='/run/max-ai-handoff.lock'):
    def result(action):
        return dict(action=action, execution_authorized=False, automatic_retry=False)
    with open(lock_path,'a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return result('WAIT_ACTIVE_JOB')
        state=store.read()
        if state['revision']!=revision: return result('STOP_STALE_REVISION')
        item=state.get('jobs',{}).get(job)
        if not item or item['state']!='STARTED': return result('STOP_JOB_NOT_STARTED')
        try:
            provider=item['provider']
            if provider not in ('codex','claude','antigravity'): return result('STOP_SCOPE_DRIFT')
            root=Path(root); path=root/provider/'scope.json'
            evidence_hash(path); scope=json.loads(path.read_text())
            if (scope['task'],scope['provider'],fingerprint(scope))!=(state['task'],provider,state['scope']) or job!=state['scope']: return result('STOP_SCOPE_DRIFT')
            decision=project_continuation(root,scope)
            if decision!=result('CONTINUE_NEXT_GATE'): return decision
            files={name:evidence_hash(root/provider/name) for name in ('scope.json','model-release.json','project-result.json','record.json','response.json')}
            body=dict(job=job,revision=revision,provider=provider,root=str(root.resolve()),files=files,synthetic_only=True,execution_authorized=False)
            receipt=Path(receipt)
            if receipt.exists():
                evidence_hash(receipt)
                if json.loads(receipt.read_text())!=body: return result('STOP_RECEIPT_DRIFT')
            else: put(receipt,body)
            if project_continuation(root,scope)!=decision or any(evidence_hash(root/provider/n)!=h for n,h in files.items()): return result('RECONCILE_SIDE_EFFECTS')
            store.job_reconcile(job,receipt,revision)
            return result('REVIEW_NEXT_GATE')
        except (OSError,ValueError,KeyError,TypeError,RuntimeError): return result('RECONCILE_SIDE_EFFECTS')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('task-dir','native-root','job','receipt'): p.add_argument('--'+name,required=True)
    p.add_argument('--revision',required=True,type=int)
    a=p.parse_args(); print(json.dumps(recover(TaskStore(a.task_dir),a.native_root,a.job,a.revision,a.receipt),sort_keys=True))
if __name__=='__main__': main()
