"""Private QA release store. No installation into system paths or release authority."""
import argparse, contextlib, fcntl, json, os, shutil, stat, tempfile
from pathlib import Path
from qa_governance import digest, load, verify_source

def manifest_id(m):
    return digest(json.dumps(m,sort_keys=True,separators=(',',':')).encode())

def flush_dir(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def atomic(p,obj):
    fd,name=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(obj,f,sort_keys=True); f.flush(); os.fsync(f.fileno())
        os.replace(name,p); flush_dir(p.parent)
    finally:
        if os.path.exists(name): os.unlink(name)

class Store:
    def __init__(self,root):
        self.root=Path(root).absolute()
        s=self.root.lstat()
        if (self.root.resolve()!=self.root or not stat.S_ISDIR(s.st_mode)
            or s.st_uid!=os.geteuid() or s.st_mode&0o077):
            raise ValueError('PRIVATE_QA_ROOT_REQUIRED')
        self.releases=self.root/'releases'
        self.pointer=self.root/'active.json'

    @contextlib.contextmanager
    def locked(self):
        fd=os.open(self.root/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.releases.mkdir(mode=0o700,exist_ok=True)
            if self.releases.is_symlink() or not self.releases.is_dir():
                raise ValueError('UNSAFE_RELEASE_DIR')
            yield
        finally: os.close(fd)

    def release(self,ident):
        if not isinstance(ident,str) or len(ident)!=64 or any(c not in '0123456789abcdef' for c in ident):
            raise ValueError('INVALID_RELEASE_ID')
        p=self.releases/ident
        if p.is_symlink() or not p.is_dir():
            raise ValueError('MISSING_RELEASE')
        m=load(p/'manifest.json')
        if manifest_id(m)!=ident:
            raise ValueError('RELEASE_MANIFEST_DRIFT')
        verify_source(p/'source',m)
        return p

    def state(self):
        if not self.pointer.exists() and not self.pointer.is_symlink():
            return {'current':None,'previous':None}
        s=load(self.pointer)
        if set(s)!={'current','previous'} or s['current']==s['previous']:
            raise ValueError('INVALID_POINTER')
        self.release(s['current'])
        if s['previous'] is not None: self.release(s['previous'])
        return s

    def stage(self,source,m):
        with self.locked():
            verify_source(source,m)
            ident=manifest_id(m)
            dest=self.releases/ident
            if dest.exists() or dest.is_symlink():
                self.release(ident); return ident
            temp=Path(tempfile.mkdtemp(prefix='.stage-',dir=self.releases))
            try:
                shutil.copytree(source,temp/'source')
                verify_source(temp/'source',m)
                atomic(temp/'manifest.json',m)
                for p in (temp/'source').rglob('*'):
                    if p.is_file():
                        with p.open('rb') as f: os.fsync(f.fileno())
                for p in sorted((p for p in (temp/'source').rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):
                    flush_dir(p)
                flush_dir(temp/'source'); flush_dir(temp)
                os.rename(temp,dest); flush_dir(self.releases)
                self.release(ident)
            finally:
                if temp.exists(): shutil.rmtree(temp)
            return ident

    def switch(self,ident):
        with self.locked():
            s=self.state(); self.release(ident)
            if s['current']!=ident:
                s={'current':ident,'previous':s['current']}
                atomic(self.pointer,s)
            return s

    def rollback(self):
        with self.locked():
            s=self.state()
            if s['previous'] is None: raise ValueError('NO_PREVIOUS_RELEASE')
            s={'current':s['previous'],'previous':s['current']}
            atomic(self.pointer,s)
            return s

    def status(self):
        with self.locked(): return self.state()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    sub=p.add_subparsers(dest='action',required=True)
    s=sub.add_parser('stage');s.add_argument('source',type=Path);s.add_argument('manifest',type=Path)
    s=sub.add_parser('switch');s.add_argument('identity')
    sub.add_parser('rollback');sub.add_parser('status')
    a=p.parse_args();store=Store(a.root)
    if a.action=='stage': result={'staged':store.stage(a.source,load(a.manifest))}
    elif a.action=='switch': result=store.switch(a.identity)
    elif a.action=='rollback': result=store.rollback()
    else: result=store.status()
    print(json.dumps(dict(result,scope='PRIVATE_QA_ONLY',release_authorized=False),sort_keys=True))

if __name__=='__main__': main()
