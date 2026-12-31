"""Portable Antigravity runtime: local verified artifact, no credentials or network."""
import argparse, hashlib, json, os, pwd, re, stat, subprocess, tempfile
from pathlib import Path

AGENT = "max-ai-agent"
HOME = Path("/var/lib/max-ai-agent")
ROOT = Path("/opt/max-ai-runtime-v050/antigravity")
AGY = ROOT / "agy"
PROFILE = ROOT / "runtime.json"
HEX = re.compile(r"[0-9a-f]{64}\Z")
ENV = {"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LC_ALL":"C"}
LIMIT=512*1024*1024

def require(ok, message):
    if not ok: raise ValueError(message)

def secure_dir(path):
    for p in (path,*path.parents):
        s=p.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,"UNSAFE_RUNTIME_DIRECTORY")

def identity():
    u=pwd.getpwnam(AGENT)
    require(u.pw_uid>0 and u.pw_gid>0 and u.pw_dir==str(HOME)
            and u.pw_shell in ("/usr/sbin/nologin","/sbin/nologin","/bin/false"),"UNSAFE_RUNTIME_IDENTITY")
    require(set(os.getgrouplist(AGENT,u.pw_gid))=={u.pw_gid},"UNSAFE_RUNTIME_GROUPS")
    secure_dir(HOME.parent)
    s=HOME.lstat()
    require(stat.S_ISDIR(s.st_mode) and (s.st_uid,s.st_gid)==(u.pw_uid,u.pw_gid)
            and not s.st_mode&0o077,"UNSAFE_RUNTIME_HOME")
    p=subprocess.run(["/usr/bin/sudo","-n","-l","-U",AGENT],capture_output=True,text=True,timeout=10,env=ENV)
    require("User "+AGENT+" is not allowed to run sudo on "+os.uname().nodename+"." in (p.stdout+p.stderr).splitlines(),"SUDO_NOT_DENIED")
    for socket in ("/run/docker.sock","/var/run/docker.sock","/run/podman/podman.sock"):
        if os.path.exists(socket):
            for flag in ("-r","-w"):
                p=subprocess.run(["/usr/sbin/runuser","-u",AGENT,"--","/usr/bin/test",flag,socket],env=ENV,timeout=10)
                require(p.returncode==1,"CONTAINER_SOCKET_ACCESS_OR_PROBE_FAILED")
    return u

def sha_file(path, *, installed=False):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and 0<s.st_size<=LIMIT,"INVALID_RUNTIME_ARTIFACT")
        if installed:
            require(s.st_uid==0 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o755,"UNSAFE_RUNTIME_BINARY")
        h=hashlib.sha256()
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
        return h.hexdigest()

def profile():
    require(os.geteuid()==0,"ROOT_REQUIRED")
    secure_dir(ROOT)
    u=identity()
    s=PROFILE.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o644 and s.st_size<=4096,"UNSAFE_RUNTIME_PROFILE")
    p=json.loads(PROFILE.read_text())
    require(set(p)=={"provider","version","sha256"} and p["provider"]=="antigravity" and p["version"]=="1.6.4"
            and isinstance(p["sha256"],str) and HEX.fullmatch(p["sha256"]),"INVALID_RUNTIME_PROFILE")
    require(sha_file(AGY,installed=True)==p["sha256"],"RUNTIME_BINARY_DRIFT")
    return u,dict(p,hostname=os.uname().nodename,uid=u.pw_uid,gid=u.pw_gid,
                  machine_id_sha256=hashlib.sha256(Path("/etc/machine-id").read_bytes()).hexdigest())

def install(artifact, expected):
    require(os.geteuid()==0 and bool(HEX.fullmatch(expected)),"ROOT_AND_SHA256_REQUIRED")
    # Read existing account and refuse surprises. Create only the dedicated account if absent.
    require(sha_file(artifact)==expected,"ARTIFACT_HASH_MISMATCH")
    secure_dir(ROOT.parent.parent)
    try: pwd.getpwnam(AGENT)
    except KeyError:
        require(not HOME.exists() and not HOME.is_symlink(),"UNCLAIMED_HOME_EXISTS")
        subprocess.run(["/usr/sbin/useradd","--system","--user-group","--create-home",
                        "--home-dir",str(HOME),"--shell","/usr/sbin/nologin",AGENT],check=True,env=ENV)
        HOME.chmod(0o700)
    identity()
    ROOT.parent.mkdir(mode=0o755,exist_ok=True); secure_dir(ROOT.parent)
    ROOT.parent.chmod(0o711)
    ROOT.mkdir(mode=0o755,exist_ok=True); secure_dir(ROOT)
    ROOT.chmod(0o711)
    if AGY.exists() or AGY.is_symlink() or PROFILE.exists() or PROFILE.is_symlink():
        _,p=profile()
        require(p["sha256"]==expected,"RUNTIME_ALREADY_INSTALLED_DIFFERENT_ARTIFACT")
        return p
    # Copy once into root-owned staging; verify staged content before publishing.
    fd,name=tempfile.mkstemp(prefix=".agy-",dir=ROOT)
    tmp=Path(name)
    try:
        reader=os.open(artifact,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"wb") as out, os.fdopen(reader,"rb") as inp:
            s=os.fstat(inp.fileno())
            require(stat.S_ISREG(s.st_mode) and 0<s.st_size<=LIMIT,"INVALID_RUNTIME_ARTIFACT")
            h=hashlib.sha256(); total=0
            for chunk in iter(lambda:inp.read(1024*1024),b""):
                total+=len(chunk); require(total<=LIMIT,"ARTIFACT_TOO_LARGE")
                h.update(chunk); out.write(chunk)
            require(h.hexdigest()==expected,"ARTIFACT_HASH_MISMATCH")
            out.flush(); os.fsync(out.fileno()); os.fchmod(out.fileno(),0o755)
        os.link(tmp,AGY)
    finally: tmp.unlink(missing_ok=True)
    # Do not execute vendor binary as root. Actual offline sandbox verifies the version.
    with PROFILE.open("x") as f:
        json.dump(dict(provider="antigravity",version="1.6.4",sha256=expected),f,sort_keys=True)
        f.flush(); os.fsync(f.fileno()); os.fchmod(f.fileno(),0o644)
    return profile()[1]

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest="action",required=True)
    a=s.add_parser("install"); a.add_argument("--artifact",type=Path,required=True); a.add_argument("--sha256",required=True)
    s.add_parser("status")
    x=p.parse_args()
    result=install(x.artifact,x.sha256) if x.action=="install" else profile()[1]
    print(json.dumps(dict(runtime=result,execution_authorized=False,login_required_on_new_vps=True),sort_keys=True))

if __name__=="__main__":main()
