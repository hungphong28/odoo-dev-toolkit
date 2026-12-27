"""Read-only runtime reconciliation; verifies finished dispatch evidence."""
import hashlib,json,argparse
from pathlib import Path
from native_controller_v050 import plan
from native_approval_v050 import fingerprint

def inspect(journal,store,task,root):
    rows=journal.status(task)
    if not rows: return {'action':'NO_ATTEMPT','execution_authorized':False}
    for index,row in enumerate(rows):
        scope,_=plan(task,row['provider']); a=fingerprint(scope)
        if row['id']!=a: return {'action':'STOP_SCOPE_DRIFT','execution_authorized':False}
        if row['state']!='FINISHED': return {'action':'RECONCILE_SIDE_EFFECTS','execution_authorized':False}
        try:
            approval=store.status(a)
            job=Path(root)/('job-'+a); manifest=job/'dispatch.sha256'
            if row['result'] in ('PRE_RELEASE_QUOTA','PRE_RELEASE_UNAVAILABLE'):
                proof=job/'preflight-unavailable.json'
                if proof.is_symlink() or not proof.is_file() or (job/'model-release.json').exists(): raise ValueError('proof')
                reason='CONFIRMED_QUOTA' if row['result']=='PRE_RELEASE_QUOTA' else 'PROVIDER_UNAVAILABLE'
                if json.loads(proof.read_text())!={'scope':a,'cleanup_verified':True,'model_released':False,'reason':reason}: raise ValueError('proof binding')
                if approval['state']!='ABORTED_PRE_RELEASE' or approval['evidence_sha256']!=hashlib.sha256(proof.read_bytes()).hexdigest(): raise ValueError('proof hash')
                continue
            if index!=len(rows)-1 or row['result'] not in ('PASSED','FAILED'): raise ValueError('terminal ordering')
            if approval['state']!='FINISHED': raise ValueError('approval')
            if manifest.is_symlink(): raise ValueError('manifest link')
            raw=manifest.read_bytes(); names=set()
            for line in raw.decode().splitlines():
                digest,name=line.split('  ',1)
                if Path(name).name!=name or name in names: raise ValueError('manifest path')
                names.add(name); path=job/name
                if path.is_symlink() or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest: raise ValueError('hash')
            if not {'record.json','response.json','model-release.json'}<=names: raise ValueError('inventory')
            record=json.loads((job/'record.json').read_text()); release=json.loads((job/'model-release.json').read_text())
            if release!={'scope':scope,'approval':a} or record['provider']!=row['provider'] or record['business_status']!=row['result']: raise ValueError('binding')
            if approval['evidence_sha256']!=hashlib.sha256(raw).hexdigest(): raise ValueError('approval evidence')
        except (ValueError,KeyError,OSError,TypeError): return {'action':'STOP_EVIDENCE_DRIFT','execution_authorized':False}
        return {'action':'CONTINUE_NEXT_GATE' if row['result']=='PASSED' else 'DEBUG_CURRENT_TASK','execution_authorized':False}

    return {'action':'WAIT_PROVIDER_AVAILABLE','execution_authorized':False}

def main():
    import os,fcntl
    from native_runner_v050 import ROOT,output
    from native_persistent_orchestrator_v050 import Orchestrator
    from native_approval_v050 import ApprovalStore
    p=argparse.ArgumentParser(); p.add_argument('task'); args=p.parse_args()
    raise PermissionError('LEGACY_HOST_RUNTIME_NOT_PROVISIONED')
    root=ROOT/'native-controller-v050'
    with open('/run/max-ai-handoff.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (root/'journal.sqlite3').is_file(): print(json.dumps({'action':'NO_ATTEMPT','execution_authorized':False})); return
        if not (root/'approvals.sqlite3').is_file(): raise RuntimeError('missing approval database')
        j=Orchestrator(root/'journal.sqlite3'); s=ApprovalStore(root/'approvals.sqlite3')
        try: print(json.dumps(inspect(j,s,args.task,root)))
        finally: j.close(); s.close()
if __name__=='__main__': main()
