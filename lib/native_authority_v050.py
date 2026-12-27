"""Root operator authorization boundary for scoped native dispatch."""
import os, secrets, sqlite3, hashlib, time, stat
from pathlib import Path
from native_approval_v050 import fingerprint
from native_dispatch_v050 import dispatch
class Authority:
    def __init__(self,path):
        path=Path(path); st=path.parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077: raise ValueError('private directory')
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or st.st_mode&0o077: raise ValueError('private database')
        finally: os.close(fd)
        self.db=sqlite3.connect(path); self.db.execute('pragma synchronous=FULL')
        self.db.execute('create table if not exists grants (id text primary key, scope text, expires integer, state text)'); self.db.commit()
    def issue(self,scope,confirmation):
        if os.getuid()!=0 or confirmation!=('APPROVE PROJECT FIXTURE' if scope.get('mode')=='PROJECT_FIXTURE_ONLY' else 'APPROVE PROJECT SYNTHETIC LIVE' if scope.get('mode')=='PROJECT_SYNTHETIC_LIVE' else 'APPROVE NATIVE MODEL'): raise PermissionError('root operator approval required')
        key=secrets.token_hex(32)
        with self.db: self.db.execute('insert into grants values (?,?,?,?)',(hashlib.sha256(key.encode()).hexdigest(),fingerprint(scope),int(time.time())+900,'READY'))
        return key
    def claim(self,key,scope):
        with self.db:
            c=self.db.execute("update grants set state='CLAIMED' where id=? and scope=? and expires>=? and state='READY'",(hashlib.sha256(key.encode()).hexdigest(),fingerprint(scope),int(time.time())))
            if c.rowcount!=1: raise PermissionError('grant unavailable')
    def execute(self,key,scope,prompt,store,ledger,job,invoke):
        if scope.get('mode') != 'INLINE_READ_ONLY': raise ValueError('legacy scope only')
        if hashlib.sha256(prompt.encode()).hexdigest()!=scope['bundle_sha256']: raise ValueError('prompt drift')
        self.claim(key,scope)
        return dispatch(store,ledger,scope,prompt,fingerprint(scope),job,invoke)
    def close(self): self.db.close()
