"""Durable single-use native dispatch approval; no provider launch."""
import os, sqlite3, hashlib, json, re, stat
from pathlib import Path

def fingerprint(scope):
    if scope.get('mode') in ('PROJECT_FIXTURE_ONLY','PROJECT_SYNTHETIC_LIVE'):
        keys={'task','provider','bundle_sha256','runner_sha256','prompt_sha256','plan_sha256','integration_sha256','mode'}
        if set(scope)!=keys or scope['provider'] not in ('codex','claude','antigravity') or not isinstance(scope['task'],str) or not re.fullmatch(r'project-[a-f0-9]{64}',scope['task']): raise ValueError('scope')
        for k in keys-{'task','provider','mode'}:
            if not isinstance(scope[k],str) or not re.fullmatch(r'[a-f0-9]{64}',scope[k]): raise ValueError(k)
        return hashlib.sha256(json.dumps(scope,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if set(scope) != {'task','provider','bundle_sha256','runner_sha256','mode'} or scope['mode'] != 'INLINE_READ_ONLY' or scope['provider'] not in ('codex','claude','antigravity'):
        raise ValueError('scope')
    if not isinstance(scope['task'],str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',scope['task']): raise ValueError('task')
    for key in ('bundle_sha256','runner_sha256'):
        if not isinstance(scope[key],str) or not re.fullmatch('[a-f0-9]{64}',scope[key]): raise ValueError(key)
    return hashlib.sha256(json.dumps(scope,sort_keys=True,separators=(',',':')).encode()).hexdigest()

class ApprovalStore:
    def __init__(self,path):
        path=Path(path)
        st=path.parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077: raise ValueError('private directory required')
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or st.st_mode&0o077: raise ValueError('private store required')
        finally: os.close(fd)
        self.db=sqlite3.connect(path,timeout=5)
        self.db.execute('pragma synchronous=FULL')
        self.db.execute('create table if not exists approvals (id text primary key, scope text not null, task text not null, state text not null, evidence text)')
        self.db.execute("create unique index if not exists active_task on approvals(task) where state in ('RESERVED','RUNNING')")
        self.db.commit()
    def reserve(self,approval_id,scope):
        if not isinstance(approval_id,str) or not re.fullmatch('[a-f0-9]{64}',approval_id): raise ValueError('approval fingerprint')
        with self.db: self.db.execute('insert into approvals values (?,?,?,?,null)',(approval_id,fingerprint(scope),scope['task'],'RESERVED'))
    def start(self,approval_id,scope):
        with self.db:
            c=self.db.execute("update approvals set state='RUNNING' where id=? and scope=? and state='RESERVED'",(approval_id,fingerprint(scope)))
            if c.rowcount!=1: raise ValueError('reservation unavailable')
    def finish(self,approval_id,evidence_sha256):
        if not isinstance(evidence_sha256,str) or not re.fullmatch('[a-f0-9]{64}',evidence_sha256): raise ValueError('evidence fingerprint')
        with self.db:
            c=self.db.execute("update approvals set state='FINISHED', evidence=? where id=? and state='RUNNING'",(evidence_sha256,approval_id))
            if c.rowcount!=1: raise ValueError('attempt unavailable')
    def status(self,approval_id):
        row=self.db.execute('select state,evidence from approvals where id=?',(approval_id,)).fetchone()
        if row is None: raise ValueError('unknown approval')
        return dict(state=row[0],evidence_sha256=row[1],reconcile_required=row[0] in ('RESERVED','RUNNING'),execution_authorized=False)
    def close(self): self.db.close()
