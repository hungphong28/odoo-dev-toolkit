"""Versioned installer, QA activation only; never changes global command paths."""
import argparse,fcntl,json,os,shutil,stat,tempfile
from pathlib import Path
from qa_governance import load,verify_source
from qa_release_store import manifest_id,flush_dir,atomic

def safe_dir(p):
    p=Path(p).absolute()
    s=p.lstat()
    if p.resolve()!=p or not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o022:
        raise ValueError('UNSAFE_INSTALL_DIR')
    return p

def verify_installed(target,manifest):
    safe_dir(target)
    if load(target/"manifest.json")!=manifest:raise ValueError("MANIFEST_DRIFT")
    safe_dir(target/"source")
    verify_source(target/"source",manifest)
    for p in (target/"source").rglob("*"):
        s=p.lstat()
        if s.st_uid!=os.geteuid() or s.st_mode&0o022:raise ValueError("UNSAFE_INSTALLED_MODE")

def install(prefix,source,manifest):
    prefix=safe_dir(prefix)
    source=Path(source).absolute()
    if source.resolve()!=source:raise ValueError("UNSAFE_SOURCE_PATH")
    if prefix.is_relative_to(source) or source.is_relative_to(prefix):
        raise ValueError('INSTALL_SOURCE_OVERLAP')
    verify_source(source,manifest)
    ident=manifest_id(manifest)
    releases=prefix/'releases'
    with os.fdopen(os.open(prefix/'install.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        releases.mkdir(mode=0o711,exist_ok=True)
        safe_dir(releases)
        releases.chmod(0o711)
        target=releases/ident
        if not target.exists() and not target.is_symlink():
            tmp=Path(tempfile.mkdtemp(prefix='.stage-',dir=releases))
            try:
                shutil.copytree(source,tmp/'source')
                verify_source(tmp/'source',manifest)
                for p in (tmp/'source').rglob('*'):
                    if p.is_dir(): p.chmod(0o755)
                    else: p.chmod(0o755 if p.relative_to(tmp/'source').parts[0]=='bin' or p.name=='install.sh' else 0o644)
                (tmp/'source').chmod(0o755)
                atomic(tmp/'manifest.json',manifest)
                (tmp/'manifest.json').chmod(0o644)
                tmp.chmod(0o755)
                for p in (tmp/'source').rglob('*'):
                    if p.is_file():
                        with p.open('rb') as f:os.fsync(f.fileno())
                for p in sorted((p for p in (tmp/'source').rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):flush_dir(p)
                flush_dir(tmp/'source');flush_dir(tmp)
                os.rename(tmp,target);flush_dir(releases)
            finally:
                if tmp.exists():shutil.rmtree(tmp)
        verify_installed(target,manifest)
        return ident

def activate(prefix,ident):
    prefix=safe_dir(prefix)
    if not isinstance(ident,str) or len(ident)!=64 or any(c not in '0123456789abcdef' for c in ident):
        raise ValueError('INVALID_RELEASE_ID')
    with os.fdopen(os.open(prefix/'install.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        d=safe_dir(prefix/'releases'/ident)
        m=load(d/'manifest.json')
        if manifest_id(m)!=ident:raise ValueError('MANIFEST_DRIFT')
        verify_installed(d,m)
        current=prefix/'current'
        if current.exists() or current.is_symlink():
            if not current.is_symlink():raise ValueError('UNSAFE_ACTIVE_POINTER')
            old=current.resolve(strict=True)
            if old.parent.parent!=prefix/'releases' or old.name!='source':
                raise ValueError('UNSAFE_ACTIVE_POINTER')
        tmp=Path(tempfile.mkdtemp(prefix='.switch-',dir=prefix))
        try:
            (tmp/'current').symlink_to(d/'source',target_is_directory=True)
            os.replace(tmp/'current',current);flush_dir(prefix)
        finally:tmp.rmdir()
        return current.resolve()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--qa-prefix',required=True,type=Path)
    p.add_argument('--manifest',required=True,type=Path)
    p.add_argument('--source',required=True,type=Path)
    a=p.parse_args()
    prefix=a.qa_prefix.absolute()
    if os.geteuid()!=0 or prefix.parent!=Path('/opt') or not prefix.name.startswith('max-toolkit-install-qa.'):
        p.error('QA prefix must be an existing /opt/max-toolkit-install-qa.* directory owned by root')
    ident=install(prefix,a.source,load(a.manifest))
    active=activate(prefix,ident)
    print(json.dumps(dict(release_id=ident,active_source=str(active),scope='QA_ONLY',release_authorized=False),sort_keys=True))

if __name__=='__main__':main()
