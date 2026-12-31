#!/usr/bin/env python3
"""Local, checksum-pinned MAX Toolkit distribution. No provider or service changes."""
import argparse, hashlib, io, json, os, re, shutil, stat, subprocess, sys, tarfile, tempfile
from pathlib import Path, PurePosixPath

LIMIT=64*1024*1024
HEX=re.compile(r"[0-9a-f]{64}\Z")
COMMANDS={"max-agent","max-browser-provision","max-browser-qa","max-context",
          "max-native-plan","max-native-status","max-project-context","max-qa-governance","max-workspace"}

def sha(data): return hashlib.sha256(data).hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)

def unique(pairs):
    d={}
    for k,v in pairs:
        require(k not in d,"DUPLICATE_JSON_KEY")
        d[k]=v
    return d

def load_json(raw):
    return json.loads(raw,object_pairs_hook=unique)

def read_package(path,expected):
    require(bool(HEX.fullmatch(expected)),"INVALID_PACKAGE_SHA256")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=LIMIT,"UNSAFE_PACKAGE")
        raw=f.read(LIMIT+1)
    require(len(raw)<=LIMIT and sha(raw)==expected,"PACKAGE_HASH_MISMATCH")
    return raw

def unpack(raw,root):
    entries={}; total=0; names=set()
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as t:
        for m in t:
            n=m.name
            p=PurePosixPath(n)
            require(not p.is_absolute() and p.as_posix()==n and ".." not in p.parts
                    and n not in names and len(names)<10000,"UNSAFE_ARCHIVE_PATH")
            names.add(n)
            require((p.parts and p.parts[0]=="source") or n=="source-manifest.json","UNEXPECTED_ARCHIVE_ENTRY")
            require(m.isdir() or m.isfile(),"UNSAFE_ARCHIVE_TYPE")
            if m.isdir():
                require(n!="source-manifest.json","INVALID_MANIFEST_ENTRY")
                continue
            require(n!="source" and 0<=m.size<=LIMIT,"INVALID_ARCHIVE_FILE")
            total+=m.size
            require(total<=LIMIT,"ARCHIVE_TOO_LARGE")
            data=t.extractfile(m).read(m.size+1)
            require(len(data)==m.size,"ARCHIVE_SIZE_DRIFT")
            entries[n]=data
    require("source-manifest.json" in entries,"MANIFEST_MISSING")
    manifest=load_json(entries.pop("source-manifest.json"))
    require(isinstance(manifest,dict) and manifest,"INVALID_MANIFEST")
    require(all(isinstance(v,str) and HEX.fullmatch(v) for v in manifest.values()),"INVALID_MANIFEST_HASH")
    require({"source/"+k for k in manifest}==set(entries),"ARCHIVE_INVENTORY_DRIFT")
    require(all(sha(entries["source/"+k])==v for k,v in manifest.items()),"ARCHIVE_SOURCE_DRIFT")
    require(entries.get("source/VERSION",b"").strip()==b"0.5.0","UNSUPPORTED_TOOLKIT_VERSION")
    require({PurePosixPath(k).name for k in manifest if PurePosixPath(k).parent==PurePosixPath("bin")}==COMMANDS,"COMMAND_INVENTORY_DRIFT")
    require("lib/versioned_install.py" in manifest,"INSTALLER_MISSING")
    for n,b in entries.items():
        p=root/n
        p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with p.open("xb") as f:f.write(b)
    m=root/"source-manifest.json"
    m.write_text(json.dumps(manifest,sort_keys=True,separators=(",",":")))
    return manifest

def secure_dir(p,uid=0):
    p=Path(p).absolute()
    for q in (p,*p.parents):
        s=q.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid==uid and not s.st_mode&0o022,"UNSAFE_INSTALL_PATH")
    return p

def engine(src,manifest,prefix):
    # Import only from checksum-verified private extraction, never inherited PYTHONPATH.
    script="""import sys,json
from pathlib import Path
src,mp,prefix=map(Path,sys.argv[1:])
sys.path.insert(0,str(src/'lib'))
from versioned_install import install
from qa_governance import load
print(install(prefix,src,load(mp)))
"""
    r=subprocess.run([sys.executable,"-I","-B","-c",script,str(src),str(manifest),str(prefix)],
        check=True,text=True,capture_output=True,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},timeout=90)
    ident=r.stdout.strip()
    require(bool(HEX.fullmatch(ident)),"INVALID_RELEASE_ID")
    return ident

def verified_release(prefix,ident):
    require(bool(HEX.fullmatch(ident)),"INVALID_RELEASE_ID")
    d=secure_dir(prefix/"releases"/ident)
    mp=d/"manifest.json"; st=mp.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and st.st_size<=LIMIT,"INVALID_INSTALLED_MANIFEST")
    m=load_json(mp.read_bytes())
    require(sha(json.dumps(m,sort_keys=True,separators=(",",":")).encode())==ident,"RELEASE_ID_DRIFT")
    src=secure_dir(d/"source")
    actual={}
    for p in src.rglob("*"):
        st=p.lstat()
        require(st.st_uid==0 and not st.st_mode&0o022,"UNSAFE_INSTALLED_ENTRY")
        require(stat.S_ISDIR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink==1),"UNSAFE_INSTALLED_TYPE")
        if stat.S_ISREG(st.st_mode):actual[p.relative_to(src).as_posix()]=sha(p.read_bytes())
    require(actual==m,"INSTALLED_SOURCE_DRIFT")
    return src

def activate(prefix,ident):
    src=verified_release(prefix,ident)
    script="""import sys
from pathlib import Path
src,prefix=map(Path,sys.argv[1:3])
sys.path.insert(0,str(src/'lib'))
from versioned_install import activate
print(activate(prefix,sys.argv[3]))
"""
    subprocess.run([sys.executable,"-I","-B","-c",script,str(src),str(prefix),ident],
        check=True,stdout=subprocess.DEVNULL,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},timeout=90)
    require((prefix/"current").resolve(strict=True)==src,"ACTIVATION_DRIFT")
    return src

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prefix",default="/opt/max-odoo-toolkit",type=Path)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("install");a.add_argument("--package",required=True,type=Path);a.add_argument("--sha256",required=True);a.add_argument("--stage-only",action="store_true")
    a=sub.add_parser("activate");a.add_argument("--release",required=True)
    sub.add_parser("status")
    x=p.parse_args()
    require(os.geteuid()==0 and sys.version_info>=(3,10),"ROOT_PYTHON_310_REQUIRED")
    os.umask(0o077)
    prefix=x.prefix.absolute()
    require(prefix.parent==Path("/opt") and (prefix.name=="max-odoo-toolkit" or prefix.name.startswith("max-toolkit-distribution-qa.")),"PREFIX_DENIED")
    secure_dir(prefix.parent)
    if x.action=="install":
        raw=read_package(x.package,x.sha256)
        with tempfile.TemporaryDirectory(prefix="max-toolkit-dist-",dir="/var/tmp") as tmp:
            tmp=Path(tmp)
            unpack(raw,tmp)
            if not prefix.exists() and not prefix.is_symlink():prefix.mkdir(mode=0o755)
            secure_dir(prefix)
            prefix.chmod(0o711)
            ident=engine(tmp/"source",tmp/"source-manifest.json",prefix)
            verified_release(prefix,ident)
            if not x.stage_only:activate(prefix,ident)
    elif x.action=="activate":
        secure_dir(prefix);ident=x.release;activate(prefix,ident)
    else:
        secure_dir(prefix)
        current=prefix/"current"
        require(current.is_symlink(),"NO_ACTIVE_RELEASE")
        target=current.resolve(strict=True)
        require(target.name=="source" and target.parent.parent==prefix/"releases","INVALID_ACTIVE_POINTER")
        ident=target.parent.name
        require(verified_release(prefix,ident)==target,"ACTIVE_DRIFT")
    print(json.dumps(dict(release_id=ident,action=x.action,prefix=str(prefix),
        path=str(prefix/"current/bin"),scope="LOCAL_TOOLKIT",
        customer_source_execution_authorized=False,production_release_authorized=False),sort_keys=True))

if __name__=="__main__":main()
