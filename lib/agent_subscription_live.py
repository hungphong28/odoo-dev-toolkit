"""Root-operated, single-use Antigravity synthetic acceptance. No customer data."""
import os, pwd, json, hashlib, subprocess, fcntl, stat
from pathlib import Path
from contextlib import ExitStack, redirect_stdout
import sys
from project_cli_v050 import private, read, put
from project_live_v050 import plan_for, execute
from native_approval_v050 import ApprovalStore, fingerprint
from native_authority_v050 import Authority
from native_persistent_orchestrator_v050 import Orchestrator
from native_execution_v050 import ExecutionLedger
from native_continuity_controller_v050 import project_continuation
from token_runtime_v050 import preflight
import agent_subscription_transport as transport
import agent_runtime_host as runtime_host

PROVIDER="antigravity"
CONFIRM="APPROVE PROJECT SYNTHETIC LIVE"

def binding():
    scope,prompt=plan_for(PROVIDER)
    check=preflight(PROVIDER)
    if check["prompt_sha256"]!=scope["prompt_sha256"] or check["bundle_sha256"]!=scope["bundle_sha256"]:
        raise ValueError("PREFLIGHT_DRIFT")
    # Bind all installed transport/security code and policy to this grant.
    base=Path(__file__).resolve().parent
    files=("agent_subscription_live.py","agent_subscription_transport.py",
           "egress_policy.py","egress_transport.py","egress_gateway.py",
           "agent_native_response.py","project_live_v050.py","agent_runtime_host.py")
    return scope,prompt,dict(scope_sha256=fingerprint(scope),
        transport_sha256={n:hashlib.sha256((base/n).read_bytes()).hexdigest() for n in files},
        endpoints=sorted(transport.HOSTS[PROVIDER]))

def host():
    user, profile=runtime_host.profile()
    ip=json.loads(subprocess.check_output(["/usr/sbin/ip","-j","address","show"],timeout=10))
    return user,tuple(x["local"] for i in ip for x in i.get("addr_info",[]) if "local" in x),profile

def lifecycle(root,action,confirmation=None):
    p=private(root)
    if p.resolve()!=p: raise ValueError("UNSAFE_ROOT")
    if os.geteuid()!=0: raise PermissionError("ROOT_REQUIRED")
    scope,prompt,b= binding()
    job=p/PROVIDER
    if action=="plan":
        job.mkdir(mode=0o700)
        put(job/"scope.json",scope); put(job/"transport-binding.json",b)
        return dict(action="PLAN_READY",binding=b,execution_authorized=False)
    if read(job/"scope.json")!=scope or read(job/"transport-binding.json")!=b:
        raise ValueError("SCOPE_OR_TRANSPORT_DRIFT")
    if action=="status":
        if (job/"started.json").exists():
            return project_continuation(p,scope)
        return dict(action="WAIT_RUN" if (job/"grant.json").exists() else "WAIT_APPROVAL",execution_authorized=False)
    if (job/"started.json").exists() or (job/"model-release.json").exists():
        raise ValueError("JOB_ALREADY_STARTED")
    if action=="offline":
        user,protected,profile=host()
        with redirect_stdout(sys.stderr):
            transport.run(PROVIDER,job,user,protected,offline=True)
        put(job/"offline-ready.json",dict(binding=b,runtime=profile))
        return dict(action="OFFLINE_READY",execution_authorized=False)
    ready=read(job/"offline-ready.json")
    user,protected,profile=host()
    if ready!=dict(binding=b,runtime=profile): raise ValueError("OFFLINE_OR_RUNTIME_DRIFT")
    with ExitStack() as stack:
        a=Authority(p/"authority.sqlite"); stack.callback(a.close)
        if action=="approve":
            if (job/"grant.json").exists(): raise ValueError("GRANT_ALREADY_EXISTS")
            key=a.issue(scope,confirmation)
            put(job/"grant.json",dict(key=key,binding=b,runtime=profile))
            return dict(action="APPROVED",execution_authorized=False)
        if action!="run": raise ValueError("INVALID_ACTION")
        grant=read(job/"grant.json")
        if grant["binding"]!=b or grant["runtime"]!=profile: raise ValueError("GRANT_DRIFT")
        transport.provider_auth_files(PROVIDER,user.pw_uid)
        s=ApprovalStore(p/"approval.sqlite"); stack.callback(s.close)
        j=Orchestrator(p/"journal.sqlite"); stack.callback(j.close)
        l=ExecutionLedger(p/"ledger.sqlite"); stack.callback(l.close)
        put(job/"started.json",b)
        def invoke(release):
            release()
            with redirect_stdout(sys.stderr):
                return transport.run(PROVIDER,job,user,protected)
        return execute(a,s,j,l,grant["key"],scope,prompt,job,invoke)

def dispatch(root,action):
    if os.geteuid()!=0: raise PermissionError("ROOT_REQUIRED")
    os.umask(0o077)
    with ExitStack() as stack:
        # Same cross-provider locks as the existing project CLI.
        for name in ("max-ai-handoff","max-agy-auth","max-codex-auth","max-claude-auth"):
            fd=os.open("/run/"+name+".lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
            f=stack.enter_context(os.fdopen(fd,"a"))
            st=os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_nlink!=1 or st.st_mode&0o022:
                raise ValueError("UNSAFE_RUNTIME_LOCK")
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        answer=input("Type "+CONFIRM+": ") if action=="approve" else None
        return lifecycle(root,action,answer)
