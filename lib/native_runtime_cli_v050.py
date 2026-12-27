"""Unified root CLI; existing execution boundary remains authoritative."""
import argparse,json,os,sys,fcntl
from native_controller_v050 import plan, main as controller_main
from native_runtime_reconcile_v050 import inspect
from native_runner_v050 import ROOT,output
from native_persistent_orchestrator_v050 import Orchestrator
from native_approval_v050 import ApprovalStore
from contextlib import ExitStack
PROVIDERS=('codex','claude','antigravity')
def decision(rows, reconciliation):
    if not rows: return 'WAIT_EXPLICIT_APPROVAL'
    if len(rows)!=1: return 'STOP_UNSUPPORTED_HISTORY'
    return reconciliation['action']
def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['plan','approve','run','status','resume']); p.add_argument('task'); g=p.add_mutually_exclusive_group(); g.add_argument('--provider',choices=PROVIDERS); g.add_argument('--providers',nargs='+',choices=PROVIDERS); a=p.parse_args(argv)
    if a.providers:
        if len(set(a.providers))!=len(a.providers): p.error('duplicate provider')
        from native_native_chain_cli_v050 import main as chain_main
        return chain_main([a.action,a.task,'--providers',*a.providers])
    if a.action in ('approve','run') and not a.provider: p.error('--provider required')
    scope,prompt=plan(a.task,a.provider or 'codex')
    if a.action=='plan':
        print(json.dumps({'scopes':[plan(a.task,x)[0] for x in PROVIDERS if not a.provider or x==a.provider],'prompt':prompt,'execution_authorized':False})); return
    raise PermissionError('LEGACY_HOST_RUNTIME_NOT_PROVISIONED')
    if a.action in ('approve','run'):
        previous=sys.argv; sys.argv=['native_controller_v050',a.action,a.task,a.provider]
        try: return controller_main()
        finally: sys.argv=previous
    root=ROOT/'native-controller-v050'
    with ExitStack() as stack:
        lock=stack.enter_context(open('/run/max-ai-handoff.lock','a')); fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not (root/'journal.sqlite3').exists(): rows=[]; result={'action':'NO_ATTEMPT'}
        else:
            j=Orchestrator(root/'journal.sqlite3'); stack.callback(j.close); rows=j.status(a.task)
            if not rows: result={'action':'NO_ATTEMPT'}
            elif not (root/'approvals.sqlite3').is_file(): result={'action':'RECONCILE_SIDE_EFFECTS'}
            else:
                s=ApprovalStore(root/'approvals.sqlite3'); stack.callback(s.close); result=inspect(j,s,a.task,root)
        print(json.dumps({'attempts':rows,'action':decision(rows,result),'execution_authorized':False,'automatic_live_failover':False}))
if __name__=='__main__': main()
