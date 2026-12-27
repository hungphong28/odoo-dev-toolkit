"""Root-only native chain entry point. Unknown native failures remain fail-closed."""
import argparse, os, sys, json, fcntl, getpass
from contextlib import ExitStack
from native_controller_v050 import plan
from native_provider_chain_v050 import run_chain
from native_authority_v050 import Authority
from native_approval_v050 import ApprovalStore
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
import native_runner_v050 as runner
PROVIDERS=('codex','claude','antigravity')
def native_invoke(files,scope,prompt,job,release):
    workspace=job/'workspace'; workspace.mkdir(mode=0o700)
    # No generic exception is converted into a provider-unavailable signal.
    try:
        return runner.execute(scope['provider'],files,prompt,workspace,job,release)
    except runner.ConfirmedQuota:
        from native_approval_v050 import fingerprint
        from native_provider_chain_v050 import PreflightUnavailable
        runner.put(job/'preflight-unavailable.json',dict(scope=fingerprint(scope),cleanup_verified=True,model_released=False,reason='CONFIRMED_QUOTA'))
        raise PreflightUnavailable()
def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['plan','approve','run','status','resume']); p.add_argument('task'); p.add_argument('--providers',nargs='+',choices=PROVIDERS,default=list(PROVIDERS)); a=p.parse_args(argv)
    if len(set(a.providers))!=len(a.providers): p.error('duplicate provider')
    scopes=[plan(a.task,x)[0] for x in a.providers]
    if a.action=='plan': print(json.dumps({'scopes':scopes,'execution_authorized':False})); return
    raise PermissionError('LEGACY_HOST_RUNTIME_NOT_PROVISIONED')
    os.umask(0o077)
    with ExitStack() as stack:
        for n in ('max-ai-handoff','max-agy-auth','max-codex-auth','max-claude-auth'):
            f=stack.enter_context(open('/run/'+n+'.lock','a')); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        root=runner.ROOT/'native-controller-v050'; root.mkdir(mode=0o700,exist_ok=True)
        j=Orchestrator(root/'journal.sqlite3'); stack.callback(j.close)
        rows=j.status(a.task)
        if a.action in ('status','resume'):
            from native_runtime_reconcile_v050 import inspect
            if not rows: result={'action':'WAIT_EXPLICIT_APPROVAL','execution_authorized':False}
            elif not (root/'approvals.sqlite3').is_file(): result={'action':'RECONCILE_SIDE_EFFECTS','execution_authorized':False}
            else:
                store=ApprovalStore(root/'approvals.sqlite3'); stack.callback(store.close)
                result=inspect(j,store,a.task,root)
            print(json.dumps(dict(result,attempts=rows))); return
        if rows: raise RuntimeError('existing history: reconcile first')
        if not sys.stdin.isatty(): raise PermissionError('interactive root required')
        auth=Authority(root/'authority.sqlite3'); stack.callback(auth.close)
        if a.action=='approve':
            print(json.dumps({'scopes':scopes,'prompt':plan(a.task,a.providers[0])[1]}))
            if input('Type APPROVE NATIVE MODEL for each listed provider: ')!='APPROVE NATIVE MODEL': raise PermissionError('approval denied')
            for scope in scopes: print(scope['provider']+': '+auth.issue(scope,'APPROVE NATIVE MODEL'))
            return
        grants=[(x,getpass.getpass(x+' one-time grant: ')) for x in a.providers]
        for d in (runner.C,runner.GW): runner.run('sha256sum','-c','evidence.sha256',cwd=d,stdout=runner.sp.DEVNULL)
        if not runner.output('docker','image','inspect','-f','{{.Id}}','node:24-bookworm-slim').startswith('sha256:115c0283a426'): raise RuntimeError('image drift')
        files=runner.extract((runner.C/'HANDOFF_EXECUTION_CONTRACT.txt').read_bytes())
        s=ApprovalStore(root/'approvals.sqlite3'); stack.callback(s.close)
        l=ExecutionLedger(root/'ledger.sqlite3'); stack.callback(l.close)
        result=run_chain(j,auth,s,l,a.task,grants,root,lambda scope,prompt,job,release:native_invoke(files,scope,prompt,job,release))
        print('BUSINESS_STATUS='+result)
        if result!='PASSED': raise SystemExit(1)
if __name__=='__main__': main()
