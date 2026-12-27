"""Root-operated synthetic controller. Uncertain attempts are never retried."""
import argparse, os, sys, json, hashlib, fcntl, re
from pathlib import Path
from contextlib import ExitStack
from native_authority_v050 import Authority
from native_approval_v050 import ApprovalStore, fingerprint
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
import native_dispatch_v050 as dispatcher
import native_runner_v050 as runner

def plan(task, provider):
    scope,prompt=dispatcher.scope_for(provider)
    scope['task']=task
    fingerprint(scope)
    return scope,prompt

def execute(journal, authority, store, ledger, scope, prompt, key, job, invoke):
    if hashlib.sha256(prompt.encode()).hexdigest()!=scope['bundle_sha256']: raise ValueError('prompt drift')
    a=fingerprint(scope)
    # Claim first: denied grants must not create active attempts. A crash here burns the grant safely.
    authority.claim(key,scope)
    with journal.db:
        if journal.status(scope['task']): raise RuntimeError('existing task: reconcile, never repeat')
        journal.db.execute('insert into attempts values (?,?,?,?,null)',(a,scope['task'],scope['provider'],'STARTED'))
    result=dispatcher.dispatch(store,ledger,scope,prompt,a,job,invoke)
    if result not in ('PASSED','FAILED'): raise RuntimeError('unknown result')
    with journal.db:
        c=journal.db.execute("update attempts set state='FINISHED',result=? where id=? and state='STARTED'",(result,a))
        if c.rowcount!=1: raise RuntimeError('journal drift')
    return result

def main():
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['plan','approve','run','status','resume']); p.add_argument('task'); p.add_argument('provider',choices=['codex','claude','antigravity']); args=p.parse_args()
    scope,prompt=plan(args.task,args.provider)
    if args.action=='plan': print(json.dumps({'scope':scope,'prompt':prompt,'execution_authorized':False})); return
    raise PermissionError('LEGACY_HOST_RUNTIME_NOT_PROVISIONED')
    os.umask(0o077)
    with ExitStack() as stack:
        for n in ('max-ai-handoff','max-agy-auth','max-codex-auth','max-claude-auth'):
            f=stack.enter_context(open('/run/'+n+'.lock','a')); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        root=runner.ROOT/'native-controller-v050'; root.mkdir(mode=0o700,exist_ok=True)
        j=Orchestrator(root/'journal.sqlite3'); stack.callback(j.close)
        rows=j.status(args.task)
        if args.action in ('status','resume'):
            print(json.dumps({'attempts':rows,'action':'RECONCILE_SIDE_EFFECTS' if any(r['state']=='STARTED' for r in rows) else 'NO_AUTOMATIC_EXECUTION','execution_authorized':False})); return
        if rows: raise RuntimeError('existing task')
        a=Authority(root/'authority.sqlite3'); stack.callback(a.close)
        if args.action=='approve':
            if not sys.stdin.isatty(): raise PermissionError('interactive root approval required')
            print(json.dumps({'scope':scope,'prompt':prompt})); print(a.issue(scope,input('Type APPROVE NATIVE MODEL: '))); return
        if not sys.stdin.isatty(): raise PermissionError('interactive grant required')
        import getpass
        key=getpass.getpass('One-time grant: ')
        for d in (runner.C,runner.GW): runner.run('sha256sum','-c','evidence.sha256',cwd=d,stdout=runner.sp.DEVNULL)
        if not runner.output('docker','image','inspect','-f','{{.Id}}','node:24-bookworm-slim').startswith('sha256:115c0283a426'): raise RuntimeError('image drift')
        files=runner.extract((runner.C/'HANDOFF_EXECUTION_CONTRACT.txt').read_bytes())
        s=ApprovalStore(root/'approvals.sqlite3'); stack.callback(s.close)
        l=ExecutionLedger(root/'ledger.sqlite3'); stack.callback(l.close)
        job=root/('job-'+fingerprint(scope)); job.mkdir(); workspace=job/'workspace'; workspace.mkdir()
        print('EVIDENCE='+str(job),flush=True)
        result=execute(j,a,s,l,scope,prompt,key,job,lambda release:runner.execute(args.provider,files,prompt,workspace,job,release))
        print('BUSINESS_STATUS='+result)
        if result!='PASSED': raise SystemExit(1)
if __name__=='__main__': main()
