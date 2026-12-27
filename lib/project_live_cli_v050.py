"""Synthetic-only native CLI. Each run needs a fresh explicit operator grant."""
import argparse, json, fcntl, subprocess
from pathlib import Path
from contextlib import ExitStack
from project_cli_v050 import private, read, put
from project_live_v050 import plan_for, execute
from native_approval_v050 import ApprovalStore, fingerprint
from native_authority_v050 import Authority
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
from native_continuity_controller_v050 import project_continuation
import native_runner_v050 as runner
from token_runtime_v050 import preflight
import hashlib

def checked_context(provider, scope, prompt):
    report = preflight(provider)
    if report["prompt_sha256"] != scope["prompt_sha256"] or report["bundle_sha256"] != scope["bundle_sha256"] or hashlib.sha256(prompt.encode()).hexdigest() != report["prompt_sha256"]:
        raise ValueError("CONTEXT_PREFLIGHT_DRIFT")
    return report

PROVIDERS=('codex','claude','antigravity')
CONFIRM='APPROVE PROJECT SYNTHETIC LIVE'

def _native_lifecycle(root, action, provider, confirmation=None):
    p=private(root)
    if provider not in PROVIDERS: raise ValueError('INVALID_PROVIDER')
    scope,prompt=plan_for(provider)
    h=fingerprint(scope); job=p/provider
    if action in ("plan", "approve", "run"):
        checked_context(provider, scope, prompt)
    if action=='plan':
        job.mkdir(mode=0o700)
        put(job/'scope.json',scope)
        return {'action':'PLAN_READY','scope_sha256':h,'execution_authorized':False}
    if read(job/'scope.json')!=scope: raise ValueError('SCOPE_DRIFT')
    if action in ('status','resume'):
        if (job/'model-release.json').exists() or (job/'workspace').exists():
            return project_continuation(p,scope)
        return {'action':'WAIT_RUN' if (job/'grant.json').exists() else 'WAIT_APPROVAL','execution_authorized':False}
    if (job/'workspace').exists() or (job/'model-release.json').exists(): raise ValueError('ALREADY_STARTED_OR_UNCERTAIN')
    with ExitStack() as stack:
        a=Authority(p/'authority.sqlite'); stack.callback(a.close)
        if action=='approve':
            if (job/'grant.json').exists(): raise ValueError('GRANT_ALREADY_EXISTS')
            key=a.issue(scope,confirmation)
            put(job/'grant.json',{'key':key,'scope_sha256':h})
            return {'action':'APPROVED','scope_sha256':h,'execution_authorized':False}
        if action!='run': raise ValueError('INVALID_ACTION')
        grant=read(job/'grant.json')
        if grant['scope_sha256']!=h: raise ValueError('GRANT_SCOPE_DRIFT')
        for d in (runner.C,runner.GW):
            subprocess.run(['sha256sum','-c','evidence.sha256'],cwd=d,check=True,stdout=subprocess.DEVNULL)
        if not runner.output('docker','image','inspect','-f','{{.Id}}','node:24-bookworm-slim').startswith('sha256:115c0283a426'): raise ValueError('IMAGE_DRIFT')
        files=runner.extract((runner.C/'HANDOFF_EXECUTION_CONTRACT.txt').read_bytes())
        s=ApprovalStore(p/'approval.sqlite'); stack.callback(s.close)
        j=Orchestrator(p/'journal.sqlite'); stack.callback(j.close)
        l=ExecutionLedger(p/'ledger.sqlite'); stack.callback(l.close)
        workspace=job/'workspace'; workspace.mkdir(mode=0o700)
        return execute(a,s,j,l,grant['key'],scope,prompt,job,lambda release:runner.execute(provider,files,prompt,workspace,job,release))


# The outer CLI holds the global runtime lock for the entire lifecycle.
from task_continuity import TaskStore, hash_value
from p07_recovery_v050 import recover

def _checkpoint_lifecycle(root, action, provider, confirmation=None):
    p=private(root)
    if provider not in PROVIDERS: raise ValueError('INVALID_PROVIDER')
    scope,_=plan_for(provider)
    h=fingerprint(scope); job=p/provider
    directory=job/'continuity'
    if action=='plan':
        result=_native_lifecycle(root,action,provider,confirmation)
        TaskStore(directory).initialize('SYNTHETIC',scope['task'],hash_value(scope),h,provider)
        return result
    # Legacy jobs remain readable but cannot start without a checkpoint.
    if not directory.exists():
        if action in ('status','resume'): return _native_lifecycle(root,action,provider,confirmation)
        raise ValueError('CHECKPOINT_REQUIRED')
    store=TaskStore(directory); state=store.read()
    if state['scope']!=h or state['provider']!=provider: raise ValueError('CHECKPOINT_SCOPE_DRIFT')
    item=state.get('jobs',{}).get(h)
    if action in ('status','resume'):
        if item and item['state']=='STARTED':
            if action=='status': return {'action':'RECONCILIATION_REQUIRED','execution_authorized':False}
            # Separate lock avoids recursively acquiring the outer runtime lock.
            return recover(store,p,h,state['revision'],directory/'receipt.json',directory/'recovery.lock')
        return _native_lifecycle(root,action,provider,confirmation)
    if item: raise ValueError('JOB_ALREADY_RECORDED')
    if action=='run':
        # Check grant before marking intent; all actual authorization remains native.
        if read(job/'grant.json')['scope_sha256']!=h: raise ValueError('GRANT_SCOPE_DRIFT')
        store.job_start(h,state['revision'])
        result=_native_lifecycle(root,action,provider,confirmation)
        decision=recover(store,p,h,state['revision']+1,directory/'receipt.json',directory/'recovery.lock')
        return dict(result,checkpoint_recovery=decision)
    return _native_lifecycle(root,action,provider,confirmation)

from p07_memory_v050 import identity, process_status, registry, verify
import os

def _guarded_lifecycle(root, action, provider, confirmation=None):
    p=private(root)
    if provider not in PROVIDERS: raise ValueError('INVALID_PROVIDER')
    job=p/provider; directory=job/'continuity'; memory=directory/'memory.json'
    process=directory/'process.json'
    if action=='plan':
        result=_checkpoint_lifecycle(root,action,provider,confirmation)
        base=Path(__file__).resolve().parent.parent
        store=TaskStore(directory)
        snapshot=directory/'initial-state.json'
        put(snapshot,store.read())
        entries=registry(dict(organization=[base/'standards/CONSTITUTION.md'],
            engineering=[base/'knowledge/registry.json'],project=[job/'scope.json'],
            task=[snapshot],execution=[],session=[]))
        put(memory,entries)
        store.checkpoint('source',memory,store.read()['revision'])
        return result
    if not directory.exists(): return _checkpoint_lifecycle(root,action,provider,confirmation)
    if not memory.exists() or not verify(read(memory)):
        return dict(action='STOP_MEMORY_DRIFT',execution_authorized=False,automatic_retry=False)
    store=TaskStore(directory); state=store.read()
    from task_continuity import evidence_hash
    if not any(x['evidence']==str(memory.absolute()) and x['sha256']==evidence_hash(memory) for x in state.get('checkpoints',[])):
        raise ValueError('MEMORY_CHECKPOINT_DRIFT')
    if action=='run':
        if state.get('jobs') or process.exists(): raise ValueError('JOB_ALREADY_RECORDED')
        put(process,identity(os.getpid()))
        store.checkpoint('session',process,state['revision'])
    if action in ('status','resume') and any(x['state']=='STARTED' for x in state.get('jobs',{}).values()):
        from p07_container_guard import observe
        if observe(job)=='ACTIVE':
            return dict(action='WAIT_ACTIVE_JOB',execution_authorized=False,automatic_retry=False)
    if action=='resume' and any(x['state']=='STARTED' for x in state.get('jobs',{}).values()):
        if not process.exists(): return dict(action='RECONCILE_SIDE_EFFECTS',execution_authorized=False,automatic_retry=False)
        if not any(x['evidence']==str(process.absolute()) and x['sha256']==evidence_hash(process) for x in state.get('checkpoints',[])):
            raise ValueError('PROCESS_CHECKPOINT_DRIFT')
        if process_status(read(process))=='IDENTITY_MATCH':
            return dict(action='WAIT_ACTIVE_JOB',execution_authorized=False,automatic_retry=False)
    return _checkpoint_lifecycle(root,action,provider,confirmation)

from p07_memory_link_v050 import sync, handoff, validate_links, verified_receipt

def lifecycle(root, action, provider, confirmation=None):
    p=private(root)
    if provider not in PROVIDERS: raise ValueError('INVALID_PROVIDER')
    d=p/provider/'continuity'
    if action=='plan' or not d.exists():
        return _guarded_lifecycle(root,action,provider,confirmation)
    store=TaskStore(d)
    state=store.read()
    validate_links(p,provider,state)
    # Keep read-only status and legacy memory drift semantics.
    if action=='status':
        if any(v['state']=='RECONCILED' for v in state.get('jobs',{}).values()):
            verified_receipt(p,provider,state)
        return _guarded_lifecycle(root,action,provider,confirmation)
    if not (d/'memory.json').exists() or not verify(read(d/'memory.json')):
        return dict(action='STOP_MEMORY_DRIFT',execution_authorized=False,automatic_retry=False)
    if action=='resume' and any(v['state']=='RECONCILED' for v in state.get('jobs',{}).values()):
        if state['scope']!=fingerprint(plan_for(provider)[0]): raise ValueError('CHECKPOINT_SCOPE_DRIFT')
        sync(p,provider)
        return dict(action='REVIEW_NEXT_GATE',execution_authorized=False,automatic_retry=False)
    if action in ('approve', 'run'):
        scope, prompt = plan_for(provider)
        checked_context(provider, scope, prompt)
    # Intent must be durable before native launch; never retry unresolved jobs.
    if action=='run':
        job=p/provider
        if (job/'workspace').exists() or (job/'model-release.json').exists():
            raise ValueError('ALREADY_STARTED_OR_UNCERTAIN')
    if action=='run' and not state.get('jobs',{}) and not (d/'process.json').exists():
        grant=read(p/provider/'grant.json')
        if grant['scope_sha256']!=state['scope'] or state['scope']!=fingerprint(plan_for(provider)[0]): raise ValueError('GRANT_SCOPE_DRIFT')
        sync(p,provider,intent=True)
    elif action in ('approve','run'):
        sync(p,provider)
    result=_guarded_lifecycle(root,action,provider,confirmation)
    if action in ('run','resume') and (result.get('action')=='REVIEW_NEXT_GATE' or result.get('checkpoint_recovery',{}).get('action')=='REVIEW_NEXT_GATE'):
        sync(p,provider)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','approve','run','status','resume','handoff'])
    parser.add_argument('--root',required=True)
    parser.add_argument('--provider',required=True,choices=PROVIDERS)
    parser.add_argument('--target-provider',choices=PROVIDERS)
    x=parser.parse_args()
    if x.action in ('approve','run','handoff'):
        raise PermissionError('LEGACY_HOST_RUNTIME_NOT_PROVISIONED')
    if (x.action=='handoff') != bool(x.target_provider): parser.error('--target-provider is required only for handoff')
    with ExitStack() as stack:
        for n in ('max-ai-handoff','max-agy-auth','max-codex-auth','max-claude-auth'):
            f=stack.enter_context(open('/run/'+n+'.lock','a')); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        confirmation=input('Type '+CONFIRM+': ') if x.action=='approve' else None
        result=handoff(x.root,x.provider,x.target_provider) if x.action=='handoff' else lifecycle(x.root,x.action,x.provider,confirmation)
        print(json.dumps(result,sort_keys=True))
        if x.action=='run' and not result.get('synthetic_acceptance'): raise SystemExit(1)
if __name__=='__main__': main()
