"""Integrated offline replay. Historical evidence is not execution authority."""
import json,hashlib,sqlite3
from pathlib import Path
from native_execution_v050 import ExecutionLedger,decide_continuation
from native_lifecycle_v050 import Journal,digest
from task_continuity import TaskStore

def require(v,m):
    if not v: raise ValueError(m)
def replay(records, artifacts, baseline, directory):
    directory=Path(directory); providers=('codex','claude','antigravity')
    require(len(records)==3 and tuple(r['provider'] for r in records)==providers,'provider order')
    require(len(artifacts)==3,'artifact count')
    scope=digest({'mode':'REPLAY','baseline':baseline,'providers':providers})
    task=TaskStore(directory/'task'); task.initialize('max-toolkit','replay',baseline,scope,'codex')
    journal=Journal(directory/'journal.sqlite3'); ledger=ExecutionLedger(directory/'ledger.sqlite3')
    states={p:dict(authenticated=True,live_verified=True,execution_authorized=True,scope_compatible=True,available=True,billing_mode='STARTER_QUOTA' if p=='antigravity' else 'SUBSCRIPTION',credit_fallback_configured=False) for p in providers}
    try:
        for i,(p,record,artifact) in enumerate(zip(providers,records,artifacts)):
            require(task.read()['provider']==p,'task provider')
            require(record['execution_kind']=='LIVE' and record['status']=='SUCCEEDED' and record.get('business_status')!='FAILED','historical success required')
            require(artifact['execution_id']==record['execution_id'],'artifact linkage')
            s=dict(mode='SIMULATED',provider=p,task='replay',live=False,baseline=baseline,execution_id=record['execution_id']); approval=digest(s)
            journal.reserve(approval,s,'replay',p); journal.start(approval,s)
            require(ledger.ingest(record)=='IMPORTED','duplicate record'); require(ledger.ingest(record)=='REUSED','dedup')
            ledger.checkpoint('replay',i,dict(provider=p,execution_id=record['execution_id'],artifact_sha256=digest(artifact)))
            journal.finish(approval,dict(mode='SIMULATED',outcome='SUCCESS',execution_id=record['execution_id']))
            require(journal.status(approval)['state']=='FINISHED','journal state')
            if i<2:
                d=decide_continuation(p,'CONFIRMED_QUOTA',states,attempted=providers[:i+1],checkpoint_verified=True)
                require(d.get('provider')==providers[i+1],'simulated router'); task.handoff(d['provider'],'confirmed_quota')
        require(len(task.read()['handoffs'])==2,'handoff count')
        return dict(totals=ledger.totals(),handoffs=2,execution_authorized=False,model_requests=0,quota_simulated=True)
    finally: journal.close(); ledger.close()
