#!/usr/bin/env python3
import os,sys,json,hashlib,re,subprocess as sp,pathlib as pl,shutil,tempfile,time,fcntl,stat
P=pl.Path
ROOT=P('/var/lib/max-odoo-toolkit/legacy-checkpoints'); RT=P('/opt/max-ai-runtime-v050'); WS=P('/var/lib/max-odoo-toolkit/legacy-workspace')
C=ROOT/'contract'; L=ROOT/'ledger'; GW=ROOT/'gateway'
def run(*a,**kw): return sp.run(list(map(str,a)),check=True,**kw)
def output(*a): return sp.check_output(list(map(str,a)),text=True).strip()
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,d):
    with p.open('x') as f: json.dump(d,f,indent=2); f.flush(); os.fsync(f.fileno())
def need(v,msg):
    if not v: raise RuntimeError(msg)
def extract(raw):
    pat=rb'(?m)^={76}\nFILE: ([^\n]+)\nSHA256: ([a-f0-9]{64})\n={76}\n'
    ms=list(re.finditer(pat,raw)); result={}
    for i,m in enumerate(ms):
        b=raw[m.end():ms[i+1].start() if i+1<len(ms) else len(raw)]
        while hashlib.sha256(b).hexdigest()!=m[2].decode() and b.endswith(b'\n'): b=b[:-1]
        need(hashlib.sha256(b).hexdigest()==m[2].decode(),'contract hash mismatch'); result[m[1].decode()]=b
    need(len(result)==17,'contract inventory'); return result


def render_runner(s,prompt):
    import shlex
    s,n=re.subn(r"'Read (?:/workspace/)?calculator\.py[\s\S]*?'",lambda m:shlex.quote(prompt),s,count=1)
    need(n==1,'prompt patch'); return s

class ConfirmedQuota(Exception):
    """All verified Gemini buckets exhausted before release and cleanup completed."""

def quota_patch(s):
    anchor='if (!buckets.every(b =>'
    need(s.count(anchor)==1,"quota anchor")
    return s.replace(anchor,'if (buckets.every(b => typeof b.remaining_fraction === "number" && b.remaining_fraction === 0)) { fs.writeFileSync("/result/quota.exhausted", "ALL_ZERO\\n", {flag:"wx"}); process.exit(86); }\n\n'+anchor,1)

def quota_retry_patch(s):
    old='QUOTA_RC=0\n\ntimeout 75 /native/agy \\\n    --no-server \\\n    --settings /code/settings.json \\\n    usage --json \\\n    > /result/quota.private.json \\\n    2> /result/quota.private.stderr || QUOTA_RC=$?\n\necho "NATIVE_QUOTA_EXIT=$QUOTA_RC"\n\ntest "$QUOTA_RC" = 0\n'
    new='quota_query() {\n    QUOTA_RC=0\n\ntimeout 75 /native/agy \\\n    --no-server \\\n    --settings /code/settings.json \\\n    usage --json \\\n    > /result/quota.private.json \\\n    2> /result/quota.private.stderr || QUOTA_RC=$?\n\n    return 0\n}\nquota_query\nif test "$QUOTA_RC" = 1 && grep -Eiq \'unexpected EOF|connection reset by peer\' /result/quota.private.stderr && ! grep -Eiq \'unauthenticated|invalid_grant|permission denied|resource_exhausted|quota exceeded|rate.limit|certificate|TLS handshake|token has expired|failed to authenticate|(^|[^0-9])(401|403|429)([^0-9]|$)\' /result/quota.private.stderr; then\n    test ! -e /result/preflight.ready\n    test ! -e /control/model-approved\n    cp /result/quota.private.stderr /result/quota.retry1.stderr\n    echo NATIVE_QUOTA_PRE_RELEASE_RETRY=1\n    sleep 2\n    quota_query\nfi\necho "NATIVE_QUOTA_EXIT=$QUOTA_RC"\ntest "$QUOTA_RC" = 0\n'
    need(s.count(old)==1,"quota retry anchor")
    return s.replace(old,new,1)

def execute(p,files,prompt,workspace,job,release):
    raise PermissionError('LEGACY_HOST_RUNTIME_NOT_PROVISIONED')
    uid,gid={'codex':(995,985),'claude':(994,984),'antigravity':(992,982)}[p]; ag=p=='antigravity'; stage=P(tempfile.mkdtemp(prefix='max-handoff-',dir='/run')); stage.chmod(0o755); cid=None; unit='max-handoff-'+stage.name.split('-')[-1]; started=False; exhausted=False
    try:
        for n in ('code','control','home','result','workspace','socket','certs'):
            (stage/n).mkdir(mode=0o755); (stage/n).chmod(0o755)
        for n in ('home','result'): os.chown(stage/n,uid,gid); (stage/n).chmod(0o700)
        os.chown(stage/'socket',65534,gid); (stage/'socket').chmod(0o750)
        for x in workspace.iterdir(): shutil.copyfile(x,stage/'workspace'/x.name); (stage/'workspace'/x.name).chmod(0o444)
        before={x.name:sha(x) for x in (stage/'workspace').iterdir()}
        src=RT/'antigravity-profile/home' if ag else RT/'isolation'/p/'home'; home=stage/'home'
        if ag:
            total=0
            for x in src.rglob('*'):
                st=x.lstat(); need((st.st_uid,st.st_gid)==(uid,gid),'profile ownership'); need(x.is_symlink() or not st.st_mode&0o077,'profile mode')
                if x.is_symlink(): need(x.resolve(strict=True).is_relative_to(src.resolve()),'profile link')
                elif x.is_file(): need(st.st_nlink==1,'profile hardlink'); total+=st.st_size
                else: need(x.is_dir(),'profile special file')
            need(total<=256*1024*1024,'profile size'); shutil.copytree(src,home,symlinks=True,dirs_exist_ok=True)
            for x in home.rglob('*'):
                if x.is_symlink(): target=(src/x.relative_to(home)).resolve(); x.unlink(); x.symlink_to(os.path.relpath(home/target.relative_to(src),x.parent))
        else:
            rel=P('.codex/auth.json' if p=='codex' else '.claude/.credentials.json'); x=src/rel; st=x.lstat(); need(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and (st.st_uid,st.st_gid)==(uid,gid) and not st.st_mode&0o077,'credential permissions'); (home/rel.parent).mkdir(mode=0o700); shutil.copyfile(x,home/rel)
            d=json.loads(x.read_text());
            if p=='codex': need(d.get('auth_mode')=='chatgpt' and not d.get('OPENAI_API_KEY'),'codex auth mode')
        for x in home.rglob('*'):
            os.chown(x,uid,gid,follow_symlinks=False)
            if not x.is_symlink(): x.chmod(0o700 if x.is_dir() else 0o600)
        if ag:
            settings=json.loads(files['antigravity/settings.json']); need(settings.get('useG1Credits') is False and 'modelProvider' not in settings,'credit settings'); profile_settings=home/'.gemini/antigravity-cli/settings.json'; need(profile_settings.parent.is_dir() and not profile_settings.is_symlink(),'profile settings path'); profile_settings.write_text(json.dumps(settings)); os.chown(profile_settings,uid,gid); profile_settings.chmod(0o600); (stage/'code/settings.json').write_text(json.dumps(settings)); (stage/'code/settings.json').chmod(0o444)
        for n in ('egress_gateway.py','egress_policy.py','egress_transport.py','transport_relay.py','proxy-bridge.js','https-probe.js'): shutil.copyfile(GW/n,stage/'code'/n); (stage/'code'/n).chmod(0o444)
        (stage/'code/gateway.py').write_bytes(files[p+'/gateway.py']); (stage/'code/gateway.py').chmod(0o444)
        s=render_runner(files[p+'/run-job.sh'].decode(),prompt)
        if ag: s=quota_retry_patch(quota_patch(s))
        if not ag:
            anchor='timeout 180 "$CODEX"' if p=='codex' else 'timeout 180 "$CLAUDE"'
            need(s.count(anchor)==1,'native command anchor')
            gate='touch /result/preflight.ready\nfor i in $(seq 1 90); do test -f /control/model-approved && break; sleep 1; done\ntest -f /control/model-approved\necho MODEL_COMMAND_STARTED=YES\n'
            s=s.replace(anchor,gate+anchor,1)
        (stage/'code/run-job.sh').write_text(s); (stage/'code/run-job.sh').chmod(0o444); run('sh','-n',stage/'code/run-job.sh')
        shutil.copyfile('/etc/ssl/certs/ca-certificates.crt',stage/'certs/ca-certificates.crt'); (stage/'certs/ca-certificates.crt').chmod(0o444)
        args=['docker','run','-d','--workdir','/workspace','--pull','never','--network','none','--read-only','--user',f'{uid}:{gid}','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','1536m','--memory-swap','1536m','--cpus','1','--pids-limit','128','--tmpfs','/tmp:rw,nosuid,nodev,size=256m,mode=1777']
        for a,b,mode in [('code','/code' if ag else '/qa','ro'),('control','/control','ro'),('home','/agent-home','rw'),('result','/result','rw'),('workspace','/workspace','ro'),('socket','/gateway','ro'),('certs','/certs','ro')]: args+=['-v',f'{stage/a}:{b}:{mode}']
        args+=['-v',f'{stage}/certs/ca-certificates.crt:/etc/ssl/certs/ca-certificates.crt:ro']
        if ag: args+=['-v',f'{RT}/antigravity/bin:/native:ro']
        else: args+=['-v',f'{RT}/node:/runtime/node:ro','-v',f'{RT}/install:/runtime/install:ro']
        args+=['node:24-bookworm-slim','/bin/sh','/code/run-job.sh' if ag else '/qa/run-job.sh']; cid=output(*args); (job/'container-id.txt').write_text(cid)
        pid=0
        for _ in range(50):
            state=json.loads(output('docker','inspect','-f','{{json .State}}',cid))
            if state['Running'] and state['Pid']>0 and P(f"/proc/{state['Pid']}/cgroup").is_file():
                pid=state['Pid']; break
            if state['Status'] in ('exited','dead'): break
            time.sleep(.2)
        put(job/'startup-state.json',{k:state[k] for k in ('Status','Running','Pid','ExitCode','OOMKilled')})
        need(pid>0,'container startup failed; see container.log and startup-state.json')
        cg=[x[3:] for x in P(f'/proc/{pid}/cgroup').read_text().splitlines() if x.startswith('0::')]; need(len(cg)==1 and cg[0]!='/' and cid in cg[0],'cgroup'); lease=stage/'code/lease.json'; put(lease,{'cgroup':cg[0],'deadline':time.monotonic()+420}); lease.chmod(0o444)
        run('systemd-run','--unit',unit,'--property=User=65534',f'--property=Group={gid}','--property=ProtectSystem=strict','--property=ProtectHome=yes','--property=PrivateTmp=yes','--property=PrivateDevices=yes','--property=NoNewPrivileges=yes','--property=CapabilityBoundingSet=','--property=RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6',f'--property=ReadWritePaths={stage}/socket',f'--property=InaccessiblePaths={stage}/home {stage}/workspace {stage}/result {RT}/isolation {RT}/antigravity-profile','--property=MemoryMax=128M','--property=TasksMax=32','--property=RuntimeMaxSec=430','/usr/bin/python3','-B',stage/'code/gateway.py',stage/'socket/egress.sock',lease); started=True
        for _ in range(100):
            if (stage/'socket/egress.sock').is_socket(): break
            time.sleep(.1)
        need((stage/'socket/egress.sock').is_socket(),'gateway startup'); (stage/'control/start').touch(mode=0o444); (stage/'control/start').chmod(0o444)
        if True:
            for _ in range(180):
                if (stage/'result/preflight.ready').exists(): break
                state=json.loads(output('docker','inspect','-f','{{json .State}}',cid))
                if not state['Running']:
                    exhausted=ag and state['Status']=='exited' and state['ExitCode']==86 and not state['OOMKilled'] and (stage/'result/quota.exhausted').is_file() and not (stage/'result/quota.exhausted').is_symlink() and (stage/'result/quota.exhausted').read_text()=='ALL_ZERO\n'
                    if exhausted: break
                    raise RuntimeError('native preflight exited')
                time.sleep(1)
            if exhausted: return None
            need((stage/'result/preflight.ready').exists(),'native preflight timeout'); release(); (stage/'control/model-approved').touch(mode=0o444); (stage/'control/model-approved').chmod(0o444)
        rc=output('timeout','240','docker','wait',cid); (job/'native-exit.txt').write_text(rc+'\n'); need(rc=='0','native exit '+rc)
        need(before=={x.name:sha(x) for x in (stage/'workspace').iterdir()},'workspace changed')
        from native_execution_v050 import parse_usage,digest
        if p=='codex':
            raw=stage/'result/events.jsonl'; ev=[json.loads(x) for x in raw.read_text().splitlines() if x.strip()]; turns=[x for x in ev if x.get('type')=='turn.completed']; threads=[x for x in ev if x.get('type')=='thread.started']; need(len(turns)==len(threads)==1 and not any(x.get('type')=='turn.failed' for x in ev),'codex events'); session=threads[0]['thread_id']; usage=parse_usage(turns[0]['usage']); response=(stage/'result/answer.txt').read_text(); need(not any(x.get('item',{}).get('type') in ('command_execution','mcp_tool_call') for x in ev),'unexpected native tool use')
        else:
            raw=stage/'result/execution.json'; d=json.loads(raw.read_text()); u=d['usage']
            if ag:
                need(d['status']=='SUCCESS' and d['num_turns']>0,'agy result'); session=d['conversation_id']; response=d['response']; usage=parse_usage(dict(u,cached_input_tokens=u['cache_read_tokens'])); need(usage['total_tokens']==u['total_tokens'],'agy total')
            else:
                need(d['type']=='result' and d['subtype']=='success' and d['is_error'] is False,'claude result'); session=d['session_id']; response=d['result']; usage=parse_usage({'input_tokens':u['input_tokens']+u['cache_read_input_tokens']+u['cache_creation_input_tokens'],'cached_input_tokens':u['cache_read_input_tokens'],'output_tokens':u['output_tokens']})
        need(usage['output_tokens']>0,'empty output'); record={'provider':p,'session_id':session,'execution_kind':'LIVE','status':'SUCCEEDED','usage':usage,'execution_sha256':sha(raw),'workspace_kind':'SYNTHETIC','workspace_write':False,'api_key_mode':False}; record['execution_id']=digest({k:record[k] for k in ('provider','session_id','execution_sha256')}); return record,response
    finally:
        if cid:
            sp.run(['docker','stop','-t','2',cid],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
            with (job/'container.log').open('w') as f: sp.run(['docker','logs',cid],stdout=f,stderr=f)
        if started:
            run('systemctl','stop',unit)
            with (job/'gateway.log').open('w') as f: sp.run(['journalctl','-u',unit,'--no-pager','-o','cat'],stdout=f,stderr=f)
        for x in (stage/'result').iterdir():
            if x.is_file() and not x.is_symlink() and x.name in ('events.jsonl','execution.json','answer.txt','codex.stderr','claude.stderr','execution.stderr','bridge.log','https-probe.log','preflight.ready','quota.private.stderr','quota.retry1.stderr'): shutil.copyfile(x,job/x.name)
        if cid:
            state=json.loads(output('docker','inspect','-f','{{json .State}}',cid))
            put(job/'final-state.json',{k:state[k] for k in ('Status','Running','ExitCode','OOMKilled')})
        (job/'evidence.sha256').write_text(''.join(sha(x)+'  '+x.name+'\n' for x in sorted(job.iterdir()) if x.is_file() and not x.is_symlink()))
        if cid: run('docker','rm',cid,stdout=sp.DEVNULL)
        shutil.rmtree(stage)
        if exhausted:
            need(not (job/'model-release.json').exists() and not (job/'preflight.ready').exists(),"uncertain quota release")
            raise ConfirmedQuota("all Gemini buckets exhausted")
