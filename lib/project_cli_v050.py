"""Offline project lifecycle and historical live reconciliation. No live transport."""
import argparse, json, os, stat
from pathlib import Path
from contextlib import ExitStack
from native_approval_v050 import ApprovalStore, fingerprint
from native_authority_v050 import Authority
from native_persistent_orchestrator_v050 import Orchestrator
from project_runtime_v050 import scope_for, run_fixture, status
from native_continuity_controller_v050 import project_continuation

def private(root):
    p=Path(root).absolute(); s=p.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077: raise ValueError('PRIVATE_DIRECTORY_REQUIRED')
    return p

def read(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_size>8388608: raise ValueError('PRIVATE_FILE_REQUIRED')
    return json.loads(p.read_text())

def put(p,obj):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f: json.dump(obj,f); f.flush(); os.fsync(f.fileno())
    fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def lifecycle(root,action,plan_args,confirmation=None,response=None):
    p=private(root); scope=scope_for(*plan_args); h=fingerprint(scope)
    if action=='plan':
        put(p/'plan.json',dict(scope=scope,scope_sha256=h)); return dict(action='PLAN_READY',scope_sha256=h,execution_authorized=False)
    if read(p/'plan.json')!=dict(scope=scope,scope_sha256=h): raise ValueError('SCOPE_DRIFT')
    with ExitStack() as stack:
        a=Authority(p/'authority.sqlite'); stack.callback(a.close)
        s=ApprovalStore(p/'approval.sqlite'); stack.callback(s.close)
        j=Orchestrator(p/'journal.sqlite'); stack.callback(j.close)
        state=status(s,j,scope)
        if action in ('status','resume'): return dict(action=state,execution_authorized=False)
        if state!='NOT_STARTED': raise ValueError('ALREADY_STARTED_OR_UNCERTAIN')
        if action=='approve':
            if (p/'grant.json').exists(): raise ValueError('GRANT_ALREADY_EXISTS')
            key=a.issue(scope,confirmation); put(p/'grant.json',dict(key=key,scope_sha256=h)); return dict(action='FIXTURE_APPROVED',execution_authorized=False)
        if action=='run':
            grant=read(p/'grant.json')
            if grant['scope_sha256']!=h: raise ValueError('GRANT_SCOPE_DRIFT')
            return run_fixture(a,s,j,grant['key'],scope,h,plan_args,response)
        raise ValueError('UNKNOWN_ACTION')

def historical(root,provider,recovery=None):
    p=private(root); scope=read(p/provider/'scope.json')
    if scope['provider']!=provider: raise ValueError('PROVIDER_DRIFT')
    return project_continuation(p,scope,recovery=recovery)

def main():
    import fcntl
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','approve','run','status','resume','historical'])
    parser.add_argument('--root',required=True); parser.add_argument('--input'); parser.add_argument('--provider',choices=['codex','claude','antigravity']); parser.add_argument('--recovery'); parser.add_argument('--confirmation'); parser.add_argument('--response')
    x=parser.parse_args()
    with open('/run/max-ai-handoff.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if x.action=='historical':
            if not x.provider: parser.error('--provider required')
            result=historical(x.root,x.provider,x.recovery)
        else:
            if not x.input: parser.error('--input required')
            result=lifecycle(x.root,x.action,read(Path(x.input)),x.confirmation,x.response)
        print(json.dumps(result,sort_keys=True))
if __name__=='__main__': main()
