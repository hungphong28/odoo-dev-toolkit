"""Offline lifecycle journal. No live execution authority or provider launch."""
import sqlite3,json,hashlib,re,os
from pathlib import Path
from contextlib import contextmanager
from native_execution_v050 import decide_continuation

def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
class Journal:
    def __init__(self,path):
        path=Path(path)
        if path.is_symlink() or not path.parent.is_dir() or path.parent.stat().st_mode & 0o077: raise ValueError('private journal directory required')
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600); os.close(fd)
        if path.stat().st_mode & 0o077: raise ValueError('private journal required')
        self.db=sqlite3.connect(path,timeout=5,isolation_level=None)
        self.db.execute('pragma synchronous=FULL')
        self.db.execute('create table if not exists attempts (approval text primary key, scope text not null, task text not null, provider text not null, state text not null, evidence text)')
        self.db.execute("create unique index if not exists one_active on attempts(task) where state in ('RESERVED','RUNNING')")
    @contextmanager
    def tx(self):
        self.db.execute('begin immediate')
        try:
            yield
            self.db.execute('commit')
        except BaseException:
            self.db.execute('rollback'); raise
    def reserve(self,approval,scope,task,provider):
        if not isinstance(approval,str) or not re.fullmatch('[a-f0-9]{64}',approval): raise ValueError('fixture approval fingerprint')
        if provider not in ('codex','claude','antigravity') or not isinstance(task,str) or not task: raise ValueError('scope')
        if not isinstance(scope,dict) or scope.get('mode')!='SIMULATED' or scope.get('provider')!=provider or scope.get('task')!=task or scope.get('live') is not False: raise ValueError('simulation only')
        with self.tx(): self.db.execute('insert into attempts values (?,?,?,?,?,null)',(approval,digest(scope),task,provider,'RESERVED'))
    def start(self,approval,scope):
        with self.tx():
            c=self.db.execute("update attempts set state='RUNNING' where approval=? and scope=? and state='RESERVED'",(approval,digest(scope)))
            if c.rowcount!=1: raise ValueError('reservation unavailable')
    def finish(self,approval,evidence):
        if not isinstance(evidence,dict) or evidence.get('mode')!='SIMULATED' or evidence.get('outcome') not in ('SUCCESS','QA_FAILED','CONFIRMED_QUOTA','PROVIDER_UNAVAILABLE','SECURITY_DENIED'): raise ValueError('fixture evidence')
        with self.tx():
            c=self.db.execute("update attempts set state='FINISHED',evidence=? where approval=? and state='RUNNING'",(json.dumps(evidence,sort_keys=True),approval))
            if c.rowcount!=1: raise ValueError('attempt unavailable')
    def status(self,approval):
        r=self.db.execute('select state,evidence from attempts where approval=?',(approval,)).fetchone()
        if not r: raise ValueError('unknown attempt')
        return {'state':r[0],'evidence':json.loads(r[1]) if r[1] else None,'execution_authorized':False,'reconcile_required':r[0] in ('RUNNING','RESERVED')}
    def close(self): self.db.close()

def next_plan(provider,failure,active=False,uncertain=False):
    return {'decision':decide_continuation(provider,failure,{},active_job=active,side_effects_uncertain=uncertain,pending_approval=True),'execution_authorized':False}
