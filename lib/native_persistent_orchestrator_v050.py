"""Persistent orchestration journal. No implicit live authorization."""
import json, sqlite3, os, stat
from pathlib import Path
from native_approval_v050 import fingerprint
from native_failover_v050 import next_step
class Orchestrator:
    def __init__(self,path):
        path=Path(path)
        st=path.parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077: raise ValueError('private directory')
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o077: raise ValueError('private journal')
        finally: os.close(fd)
        self.db=sqlite3.connect(path)
        self.db.execute('pragma synchronous=FULL')
        self.db.execute('create table if not exists attempts (id text primary key, task text, provider text, state text, result text, unique(task,provider))')
        self.db.execute("create unique index if not exists active on attempts(task) where state='STARTED'")
        self.db.commit()
    def status(self,task):
        return [dict(id=a,provider=p,state=s,result=r) for a,p,s,r in self.db.execute('select id,provider,state,result from attempts where task=? order by rowid',(task,))]
    def run(self,scope,prompt,dispatch,*,mode='OFFLINE'):
        if scope.get('mode') != 'INLINE_READ_ONLY': raise ValueError('legacy scope only')
        if mode!='OFFLINE': raise ValueError('live authority not configured')
        a=fingerprint(scope)
        import hashlib
        if hashlib.sha256(prompt.encode()).hexdigest()!=scope['bundle_sha256']: raise ValueError('prompt drift')
        with self.db: self.db.execute('insert into attempts values (?,?,?,?,null)',(a,scope['task'],scope['provider'],'STARTED'))
        # An exception deliberately leaves STARTED; no automatic retry.
        result=dispatch(scope,prompt,a)
        if result not in ('PASSED','FAILED'): raise ValueError('unknown result')
        with self.db:
            self.db.execute("update attempts set state='FINISHED',result=? where id=? and state='STARTED'",(result,a))
        return result
    def plan(self,task,provider,failure,states,*,checkpoint_verified=False):
        rows=self.status(task)
        if any(r['state']=='STARTED' for r in rows): return dict(action='RECONCILE_SIDE_EFFECTS',execution_authorized=False)
        return next_step(provider,failure,states,approval_state='FINISHED' if rows else 'NONE',checkpoint_verified=checkpoint_verified,attempted=tuple(r['provider'] for r in rows))
    def close(self): self.db.close()
