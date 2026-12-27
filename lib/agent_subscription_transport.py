"""Installed Antigravity transport for fixed synthetic acceptance only."""
import hashlib
import json
import os
import pathlib
import pwd
import socket
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from egress_policy import CANDIDATE_ENDPOINTS
from egress_transport import identify_peer, parse_connect, plan_connection, connect_pinned, TransportDenied
from egress_gateway import read_connect, inspect_tls, bounded_relay, verify_lease, JobLease
from agent_native_response import normalize, _unique, _invalid_constant

AGENT = "max-ai-agent"
HOME = pathlib.Path("/var/lib/max-ai-agent")
RUNTIME = "/opt/max-ai-runtime-v050"
from agent_runtime_host import AGY as MANAGED_AGY
AGY = str(MANAGED_AGY)
HOSTS = {"antigravity": frozenset(("oauth2.googleapis.com",
    "daily-cloudcode-pa.googleapis.com","www.googleapis.com"))}
AUTH = {
    "claude": (
        ".claude/.credentials.json",
    ),
    "antigravity": (
        ".gemini/antigravity-cli/antigravity-oauth-token-unified-session",
        ".gemini/antigravity-cli/antigravity-oauth-token-unified",
    ),
}

def safe_auth(path, uid, *, allow_empty=False):
    if path.resolve(strict=True)!=path:
        raise ValueError("AUTH_SYMLINK_DENIED")
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode):
        raise ValueError("AUTH_NOT_REGULAR")
    if s.st_uid!=uid:
        raise ValueError("AUTH_OWNER_MISMATCH")
    if s.st_nlink!=1:
        raise ValueError("AUTH_HARDLINK_DENIED")
    if s.st_mode&0o077:
        raise ValueError("AUTH_PERMISSION_DENIED")
    if not 0<=s.st_size<=1024*1024:
        raise ValueError("AUTH_SIZE_DENIED")
    if not s.st_size and not allow_empty:
        raise ValueError("AUTH_EMPTY")
    return s.st_size

def provider_auth_files(provider, uid):
    paths=tuple(HOME / relative for relative in AUTH[provider])
    sizes=[safe_auth(p, uid, allow_empty=(provider=="antigravity"))
           for p in paths]
    if not any(sizes):
        raise ValueError("AUTH_PROFILE_EMPTY")
    return paths

def validate_result(provider, raw, rc):
    from native_execution_v050 import parse_usage, digest
    r=normalize(provider,raw,rc,expected_marker="MAX_PROJECT_RESULT 42")
    if r["code"]!="completed" or provider!="antigravity":
        raise ValueError("NATIVE_NOT_SUCCESS")
    d=json.loads(raw,object_pairs_hook=_unique,parse_constant=_invalid_constant)
    u=d["usage"]
    usage=parse_usage(dict(u,cached_input_tokens=u["cache_read_tokens"]))
    if (type(d["num_turns"]) is not int or d["num_turns"]<1 or
        usage["total_tokens"]!=u["total_tokens"] or not usage["output_tokens"]):
        raise ValueError("NATIVE_USAGE_INVALID")
    session=d["conversation_id"]
    if not isinstance(session,str) or not 1<=len(session)<=256:
        raise ValueError("NATIVE_SESSION_INVALID")
    record=dict(provider=provider,session_id=session,execution_kind="LIVE",
        status="SUCCEEDED",usage=usage,execution_sha256=r["response_sha256"],
        workspace_kind="SYNTHETIC",workspace_write=False,api_key_mode=False)
    record["execution_id"]=digest({k:record[k] for k in ("provider","session_id","execution_sha256")})
    return record,d["response"]

class Broker:
    def __init__(self, path, provider, uid, gid, cgroup, protected, *, resolver=socket.getaddrinfo, connector=connect_pinned):
        self.path=path; self.provider=provider; self.uid=uid; self.gid=gid
        self.lease=JobLease(provider,uid,gid,cgroup,time.monotonic()+160)
        self.protected=protected; self.resolver=resolver; self.connector=connector
        self.events=[]; self.lock=threading.Lock(); self.stop=threading.Event()
        self.server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.server.bind(str(path)); os.chown(path,0,gid); os.chmod(path,0o660)
        self.server.listen(8); self.server.settimeout(.2)
        self.slots=threading.BoundedSemaphore(4); self.threads=[]; self.total=0
        self.accept_thread=threading.Thread(target=self.accept,daemon=True)
    def record(self,host,result):
        with self.lock: self.events.append({"host":host,"result":result})
    def accept(self):
        while not self.stop.is_set():
            try: c,_=self.server.accept()
            except socket.timeout: continue
            except OSError: break
            self.total+=1
            if self.total>40 or not self.slots.acquire(blocking=False):
                c.close(); self.record(None,"CONNECTION_LIMIT"); continue
            t=threading.Thread(target=self.handle,args=(c,),daemon=True)
            self.threads.append(t); t.start()
    def handle(self,c):
        host=None; sent=False; upstream=None
        try:
            peer=identify_peer(c,{self.uid:(self.provider,self.gid)})
            verify_lease(peer,self.lease)
            raw=read_connect(c,timeout=5)
            host=parse_connect(raw).host
            _,d=plan_connection(c,raw,identities={self.uid:(self.provider,self.gid)},
                 approved_hosts={self.provider:HOSTS[self.provider]},protected_addresses=self.protected,
                 resolver=self.resolver)
            verify_lease(peer,self.lease)
            c.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n"); sent=True
            hello=inspect_tls(c,host,timeout=5)
            verify_lease(peer,self.lease)
            if self.stop.is_set(): raise RuntimeError("BROKER_CLOSED")
            upstream=self.connector(d,protected_addresses=self.protected,timeout=4)
            upstream.sendall(hello)
            self.record(host,"CONNECTED_TLS_SNI")
            bounded_relay(c,upstream,max_bytes=8*1024*1024,idle_timeout=45,total_timeout=105,
                          cancelled=lambda:self.stop.is_set() or time.monotonic()>=self.lease.expires_at)
            self.record(host,"RELAY_CLOSED")
        except Exception as exc:
            # Never emit arbitrary native/HTTP/error text, only known type names.
            from egress_transport import TransportDenied
            from egress_gateway import GatewayDenied
            from egress_policy import PolicyDenied
            reason=str(exc) if isinstance(exc,(TransportDenied,GatewayDenied,PolicyDenied)) and str(exc).replace("_","").isalnum() else type(exc).__name__
            self.record(host,reason)
            if not sent:
                try: c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                except OSError: pass
        finally:
            c.close()
            if upstream is not None: upstream.close()
            self.slots.release()
    def start(self): self.accept_thread.start()
    def close(self):
        self.stop.set(); self.server.close(); self.accept_thread.join(1)
        for t in self.threads: t.join(2)
        if any(t.is_alive() for t in self.threads):
            raise RuntimeError("BROKER_THREAD_UNRESOLVED")

# Runs inside the provider's private network/filesystem namespace.
SANDBOX = r"""
import json, os, pathlib, selectors, shutil, socket, subprocess, sys, threading
provider=sys.argv[1]
print("MAX_STAGE_SANDBOX_ENTERED",file=sys.stderr,flush=True)
assert os.getuid()!=0 and all(n=="lo" for _,n in socket.if_nameindex())
status=dict(x.split(":",1) for x in pathlib.Path("/proc/self/status").read_text().splitlines() if ":" in x)
assert int(status["CapEff"].strip(),16)==0 and status["NoNewPrivs"].strip()=="1"
assert not any(line.split()[1]=="00000000" for line in pathlib.Path("/proc/net/route").read_text().splitlines()[1:] if len(line.split())>1)
for p in ("/root","/home","/var/lib/max-ai-agent","/run/docker.sock","/var/run/docker.sock"):
    assert not os.path.exists(p)
home=pathlib.Path("/tmp/home")
home.mkdir(mode=0o700)
for index, relative in enumerate(json.loads(sys.argv[3])):
    auth = home / relative
    auth.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    shutil.copyfile("/auth/token-"+str(index), auth)
    os.chmod(auth, 0o600)
print("MAX_STAGE_PROFILE_COPIED",file=sys.stderr,flush=True)
# A local TCP proxy adapter bridges to the host's private AF_UNIX broker.
listener=socket.socket(); listener.bind(("127.0.0.1",0)); listener.listen(8)
port=listener.getsockname()[1]
slots=threading.BoundedSemaphore(4)
def relay(c):
    try:
        with c, socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as u:
            u.settimeout(8); u.connect("/broker/gate.sock")
            c.settimeout(45); u.settimeout(45)
            with selectors.DefaultSelector() as sel:
                sel.register(c,selectors.EVENT_READ,u); sel.register(u,selectors.EVENT_READ,c)
                while True:
                    ready=sel.select(45)
                    if not ready: break
                    for k,_ in ready:
                        chunk=k.fileobj.recv(16384)
                        if not chunk: return
                        k.data.sendall(chunk)
    except OSError: pass
    finally: slots.release()
def serve():
    while True:
        try: c,_=listener.accept()
        except OSError: return
        if not slots.acquire(False): c.close(); continue
        threading.Thread(target=relay,args=(c,),daemon=True).start()
threading.Thread(target=serve,daemon=True).start()
proxy="http://127.0.0.1:"+str(port)
env=dict(os.environ,HOME=str(home),HTTPS_PROXY=proxy,HTTP_PROXY=proxy,https_proxy=proxy,http_proxy=proxy,NO_PROXY="",no_proxy="")
print("MAX_STAGE_PROXY_READY",file=sys.stderr,flush=True)
if sys.argv[4]=="offline":
    exe="/opt/max-ai-runtime-v050/install/node_modules/.bin/claude" if provider=="claude" else "/agy"
    expected=b"2.1.353" if provider=="claude" else b"1.6.4"
    v=subprocess.run([exe,"--version"],capture_output=True,timeout=15,env=env)
    assert v.returncode==0 and v.stdout.split()[0]==expected, "OFFLINE_VERSION_DRIFT"
    with socket.create_connection(("127.0.0.1",port),timeout=5) as test:
        test.sendall(b"CONNECT example.invalid:443 HTTP/1.1\r\nHost: example.invalid:443\r\n\r\n")
        assert test.recv(4096).startswith(b"HTTP/1.1 403 "), "OFFLINE_DENY_GATE_FAILED"
    if provider=="antigravity":
        nested=subprocess.run(["/usr/bin/unshare","--user","/usr/bin/true"],
                              capture_output=True,timeout=5)
        assert nested.returncode!=0, "NESTED_USERNS_NOT_DENIED"
        print("OUTER_SANDBOX_NESTED_USERNS_DENIED",file=sys.stderr,flush=True)
    print("OFFLINE_STACK_READY")
    sys.exit(0)
# Only native OAuth profile is present. No inherited environment or configured API key.
if provider=="claude":
    exe="/opt/max-ai-runtime-v050/install/node_modules/.bin/claude"
    env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",ENABLE_CLAUDEAI_MCP_SERVERS="false",DISABLE_AUTOUPDATER="1")
    v=subprocess.run([exe,"--version"],capture_output=True,timeout=10,env=env)
    assert v.returncode==0 and v.stdout.split()[0]==b"2.1.353", "CLAUDE_VERSION_DRIFT"
    p=subprocess.run([exe,"auth","status","--json"],capture_output=True,timeout=15,env=env)
    try:
        d=json.loads(p.stdout)
        assert p.returncode==0 and d.get("loggedIn") is True and d.get("authMethod")=="claude.ai" and d.get("apiProvider")=="firstParty" and d.get("subscriptionType")=="pro"
    except Exception:
        print("CLAUDE_SUBSCRIPTION_NOT_VERIFIED",file=sys.stderr); sys.exit(11)
    argv=[exe,"--print","--output-format","json","--permission-mode","plan","--restricted","--strict-mcp-config","--mcp-config",'{"mcpServers":{}}',"--no-session-persistence","--no-chrome","--safe-mode","--tools",""]
else:
    exe="/agy"
    env["GODEBUG"]="tlsechgrease=0"
    v=subprocess.run([exe,"--version"],capture_output=True,timeout=10,env=env)
    assert v.returncode==0 and v.stdout.split()[0]==b"1.6.4", "AGY_VERSION_DRIFT"
    if sys.argv[4]=="ech_probe":
        # Native auth-status only. The host broker has no upstream capability.
        try:
            subprocess.run([exe,"login","--status"],capture_output=True,timeout=25,env=env)
        except subprocess.TimeoutExpired:
            pass
        print("OFFLINE_ECH_PROBE_COMPLETE")
        sys.exit(0)
    p=subprocess.run([exe,"login","--status"],capture_output=True,timeout=20,env=env)
    if p.returncode!=0:
        print("ANTIGRAVITY_OAUTH_NOT_VERIFIED",file=sys.stderr); sys.exit(12)
    # The outer bwrap denies nested user namespaces and is the security boundary.
    # Avoid requesting the provider's second sandbox inside this verified scope.
    argv=[exe,"--no-server","--mode","plan","--disable-slash-commands","--output-format","json","--print-timeout","80s","--print"]
print("MAX_STAGE_AUTH_VERIFIED",file=sys.stderr,flush=True)
if provider=="antigravity":
    argv.append(sys.argv[2])
print("MAX_STAGE_SYNTHETIC_START",file=sys.stderr,flush=True)
if provider=="antigravity":
    argv[1:1]=["--log-file","/tmp/agy-diagnostic.log"]
p=subprocess.run(argv,input=sys.argv[2].encode() if provider=="claude" else b"",capture_output=True,timeout=95,env=env)
if p.returncode and provider=="antigravity":
    import re
    try:
        with open("/tmp/agy-diagnostic.log","rb") as f:
            log=f.read(2*1024*1024)
    except OSError:
        log=b""
    evidence=(p.stdout[:262144]+b"\n"+p.stderr[:262144]+b"\n"+log).lower()
    patterns={
        "QUOTA": rb"resource.exhausted|quota.exceeded|rate.limit|too many requests",
        "AUTH": rb"unauthenticated|invalid.grant|token.expired|authentication.failed",
        "PERMISSION": rb"permission.denied|access.denied|forbidden",
        "PROXY": rb"proxyconnect|proxy error|proxy authentication|connect tunnel|403 forbidden",
        "TLS": rb"tls handshake|certificate verify|x509:",
        "NETWORK": rb"connection refused|connection reset|broken pipe|unexpected eof|network is unreachable|no such host",
        "TIMEOUT": rb"deadline exceeded|timed out|timeout",
        "SANDBOX": rb"sandbox.{0,40}(failed|unavailable|not supported)|bwrap:",
        "ACCOUNT": rb"account.{0,50}(ineligible|not eligible|not enabled|unsupported)",
        "MODEL": rb"model.{0,50}(not found|unavailable|not supported)",
        "SERVER": rb"internal server error|service unavailable|backend error",
    }
    print("MAX_DIAG_STDOUT_BYTES="+str(len(p.stdout)),file=sys.stderr)
    print("MAX_DIAG_STDERR_BYTES="+str(len(p.stderr)),file=sys.stderr)
    print("MAX_DIAG_LOG_BYTES="+str(len(log)),file=sys.stderr)
    for label,pattern in patterns.items():
        if re.search(pattern,evidence):
            print("MAX_DIAG_"+label,file=sys.stderr)
    primary=(p.stdout[:262144]+b"\n"+p.stderr[:262144]).lower()
    for label,pattern in patterns.items():
        if re.search(pattern,primary):
            print("MAX_DIAG_PRIMARY_"+label,file=sys.stderr)
    for host,label in ((b"play.googleapis.com","PLAY"),(b"aicode.googleapis.com","AICODE"),(b"daily-cloudcode-pa.googleapis.com","CLOUDCODE")):
        if host in primary:
            print("MAX_DIAG_PRIMARY_HOST_"+label,file=sys.stderr)
    extra_patterns={
        "EXEC_MISSING": rb"executable file not found|command not found|exec.{0,80}no such file",
        "USERNS": rb"user namespace|unshare.{0,80}operation not permitted",
        "ENTITLEMENT": rb"entitlement|not entitled|subscription.{0,40}(required|invalid|expired)",
        "GRPC_QUOTA": rb"resource_exhausted|resource exhausted",
        "GRPC_AUTH": rb"unauthenticated|permission_denied",
    }
    for label,pattern in extra_patterns.items():
        if re.search(pattern,primary):
            print("MAX_DIAG_PRIMARY_"+label,file=sys.stderr)
    try:
        native=json.loads(p.stdout)
        if isinstance(native,dict):
            status=native.get("status")
            if isinstance(status,str) and status in ("SUCCESS","ERROR","FAILURE","FAILED","CANCELLED","TIMEOUT"):
                print("MAX_DIAG_NATIVE_STATUS_"+status,file=sys.stderr)
            if "error" in native:
                print("MAX_DIAG_NATIVE_ERROR_FIELD",file=sys.stderr)
            if isinstance(native.get("usage"),dict):
                print("MAX_DIAG_NATIVE_USAGE_FIELD",file=sys.stderr)
            err=native.get("error")
            if isinstance(err,dict):
                code=err.get("code")
                if type(code) is int and code in (400,401,403,404,408,429,500,502,503,504):
                    print("MAX_DIAG_NATIVE_HTTP_"+str(code),file=sys.stderr)
    except (ValueError,TypeError):
        print("MAX_DIAG_NATIVE_JSON_UNPARSEABLE",file=sys.stderr)
    for code in (400,401,403,404,408,429,500,502,503,504):
        if re.search(rb"(?:http(?:/[0-9.]+)?|status(?:_code| code)?|code)[ :\"=]+"
                     +str(code).encode()+rb"\b",evidence):
            print("MAX_DIAG_HTTP_"+str(code),file=sys.stderr)
    # Native output and log remain inside the disposable sandbox on failure.
else:
    sys.stdout.buffer.write(p.stdout)
sys.exit(p.returncode if 0<=p.returncode<=255 else 125)
"""

def run(provider,out,user,protected, *, offline=False, ech_probe=False):
    if provider!="antigravity" or ech_probe:
        raise ValueError("UNSUPPORTED_INSTALLED_TRANSPORT")
    from project_live_v050 import plan_for
    _,prompt=plan_for(provider)
    if ech_probe and (offline or provider!="antigravity"):
        raise ValueError("INVALID_ECH_PROBE_SCOPE")
    if HOSTS[provider]!=CANDIDATE_ENDPOINTS[provider]: raise ValueError("POLICY_NOT_STAGED")
    auth_files = () if offline else provider_auth_files(provider, user.pw_uid)
    name="max-p0304-"+provider+"-"+uuid.uuid4().hex[:10]
    unit=name+".scope"
    cgroup="/system.slice/"+unit
    with tempfile.TemporaryDirectory(prefix="max-p0304-online.",dir="/var/tmp") as tmp:
        base=pathlib.Path(tmp); os.chmod(base,0o711)
        b=base/"broker"; b.mkdir(); os.chown(b,0,user.pw_gid); os.chmod(b,0o710)
        if offline:
            fixtures=[]
            for index in range(len(AUTH[provider])):
                fixture=base/("fixture-"+str(index))
                fixture.write_text("SYNTHETIC_ONLY")
                os.chown(fixture,user.pw_uid,user.pw_gid)
                os.chmod(fixture,0o600)
                fixtures.append(fixture)
            auth_files=tuple(fixtures)
        def no_network(*args,**kwargs):
            raise RuntimeError("OFFLINE_UPSTREAM_DENIED")
        def probe_resolver(host, port, **kwargs):
            if host not in HOSTS[provider] or port!=443:
                raise RuntimeError("OFFLINE_PROBE_UNAPPROVED_DESTINATION")
            # Synthetic address only; probe_connector never connects.
            return [(socket.AF_INET,socket.SOCK_STREAM,socket.IPPROTO_TCP,"",("8.8.8.8",443))]
        def probe_connector(*args,**kwargs):
            raise TransportDenied("OFFLINE_ECH_PROBE_STOP")
        broker=Broker(b/"gate.sock",provider,user.pw_uid,user.pw_gid,cgroup,protected,
                      resolver=probe_resolver if ech_probe else no_network if offline else socket.getaddrinfo,
                      connector=probe_connector if ech_probe else no_network if offline else connect_pinned)
        cmd=["/usr/bin/systemd-run","--scope","--quiet","--unit",name,"--slice","system.slice",
             "-p","MemoryMax=1536M","-p","TasksMax=128","-p","CPUQuota=200%",
             "/usr/sbin/runuser","-u",AGENT,"--","/usr/bin/env","-i","PATH=/usr/bin:/bin",
             "/usr/bin/setpriv","--no-new-privs","/usr/bin/bwrap","--unshare-all","--unshare-user","--disable-userns","--die-with-parent","--new-session","--cap-drop","ALL","--clearenv",
             "--ro-bind","/usr","/usr","--proc","/proc","--dev","/dev","--tmpfs","/tmp"]
        for p in ("/bin","/lib","/lib64","/sbin"):
            if os.path.islink(p): cmd+=["--symlink",os.readlink(p),p]
            elif os.path.isdir(p): cmd+=["--ro-bind",p,p]
        cmd+=["--ro-bind","/etc/ssl/certs","/etc/ssl/certs",
              "--ro-bind",str(b),"/broker",
              "--setenv","PATH","/usr/bin:/bin",
              "--setenv","HOME","/tmp/home","--setenv","LANG","C.UTF-8",
              "--dir","/work","--chdir","/work"]
        if provider=="claude": cmd+=["--ro-bind",RUNTIME,RUNTIME]
        else: cmd+=["--ro-bind",AGY,"/agy"]
        for index, auth in enumerate(auth_files):
            cmd += ["--ro-bind", str(auth), "/auth/token-"+str(index)]
        cmd+=["--","/usr/bin/python3","-c",SANDBOX,provider,prompt,json.dumps(AUTH[provider]),"ech_probe" if ech_probe else "offline" if offline else "online"]
        broker.start()
        p=None
        try:
            p=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=140,cwd="/")
        finally:
            try:
                subprocess.run(["/usr/bin/systemctl","stop",unit],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
                state=subprocess.run(["/usr/bin/systemctl","show",unit,"-p","ActiveState","--value"],capture_output=True,timeout=10)
                if state.stdout.strip() not in (b"inactive",b"failed",b""):
                    raise RuntimeError("SCOPE_NOT_TERMINATED")
            finally:
                broker.stop.set()
            try: broker.close()
            finally: (out/(provider+("-ech-probe-egress.json" if ech_probe else "-offline-egress.json" if offline else "-egress.json"))).write_text(json.dumps(broker.events,indent=2))
        if p is None: raise RuntimeError("NATIVE_TIMEOUT")
        if ech_probe:
            assert p.returncode==0 and p.stdout.strip()==b"OFFLINE_ECH_PROBE_COMPLETE", "ECH_PROBE_LAUNCH_FAILED"
            assert not any(e["result"] in ("CONNECTED_TLS_SNI","ECH_DENIED") for e in broker.events), "ECH_OR_UPSTREAM_DENIED"
            assert any(e["host"]=="oauth2.googleapis.com" and e["result"]=="OFFLINE_ECH_PROBE_STOP" for e in broker.events), "OAUTH2_CLEAR_SNI_NOT_OBSERVED"
            print("ANTIGRAVITY_ACTUAL_CLEAR_SNI=PASS",flush=True)
            print("ECH_PROBE_UPSTREAM_CONNECTIONS=0",flush=True)
            return
        if offline:
            (out/(provider+"-offline-launch.log")).write_bytes(p.stdout+b"\n"+p.stderr)
            if p.returncode:
                print(p.stderr.decode(errors="replace")[-4000:],flush=True)
                raise RuntimeError("OFFLINE_STACK_FAILED")
            assert p.stdout.strip()==b"OFFLINE_STACK_READY"
            assert broker.events==[{"host":"example.invalid","result":"PROVIDER_HOST_DENIED"}], broker.events
            if provider=="antigravity":
                assert b"OUTER_SANDBOX_NESTED_USERNS_DENIED" in p.stderr
                print("OUTER_SANDBOX_NESTED_USERNS_DENIED=PASS",flush=True)
            print(provider.upper()+"_ACTUAL_SCOPE_PROXY_DENY=PASS",flush=True)
            return
        for marker in (b"MAX_STAGE_SANDBOX_ENTERED",b"MAX_STAGE_PROFILE_COPIED",b"MAX_STAGE_PROXY_READY",b"MAX_STAGE_AUTH_VERIFIED",b"MAX_STAGE_SYNTHETIC_START"):
            if marker in p.stderr: print(provider.upper()+"_"+marker.decode(),flush=True)
        if p.returncode:
            print(provider.upper()+"_EXIT_CODE="+str(p.returncode),flush=True)
            for marker in (b"CLAUDE_SUBSCRIPTION_NOT_VERIFIED",b"ANTIGRAVITY_OAUTH_NOT_VERIFIED"):
                if marker in p.stderr: print(marker.decode(),flush=True)
            # Persist only enumerated diagnostic markers and bounded numeric sizes.
            import re
            markers=[]
            for line in p.stderr.splitlines():
                if re.fullmatch(rb"MAX_DIAG_(?:PRIMARY_(?:QUOTA|AUTH|PERMISSION|PROXY|TLS|NETWORK|TIMEOUT|SANDBOX|ACCOUNT|MODEL|SERVER|HOST_(?:PLAY|AICODE|CLOUDCODE)|EXEC_MISSING|USERNS|ENTITLEMENT|GRPC_QUOTA|GRPC_AUTH)|NATIVE_(?:STATUS_(?:SUCCESS|ERROR|FAILURE|FAILED|CANCELLED|TIMEOUT)|ERROR_FIELD|USAGE_FIELD|JSON_UNPARSEABLE|HTTP_(?:400|401|403|404|408|429|500|502|503|504))|QUOTA|AUTH|PERMISSION|PROXY|TLS|NETWORK|TIMEOUT|SANDBOX|ACCOUNT|MODEL|SERVER|HTTP_(?:400|401|403|404|408|429|500|502|503|504)|(?:STDOUT|STDERR|LOG)_BYTES=[0-9]{1,9})",line):
                    markers.append(line.decode("ascii"))
            diag=dict(provider=provider,exit_code=p.returncode,markers=sorted(set(markers)))
            (out/(provider+"-diagnostic.json")).write_text(json.dumps(diag,indent=2))
            print(json.dumps(diag),flush=True)
            raise RuntimeError("NATIVE_CALL_FAILED")
        if not any(e["result"]=="CONNECTED_TLS_SNI" for e in broker.events):
            raise RuntimeError("NO_BROKERED_UPSTREAM")
        record,response=validate_result(provider,p.stdout,p.returncode)
        r=dict(record)
        r["egress_hosts"]=sorted({e["host"] for e in broker.events if e["result"]=="CONNECTED_TLS_SNI"})
        r["approval_scope"]="ONE_SYNTHETIC_TASK_ONLY"
        (out/(provider+"-result.json")).write_text(json.dumps(r,indent=2))
        print(provider.upper()+"_CONTROLLED_SYNTHETIC_QA=PASS",flush=True)
        return record,response

