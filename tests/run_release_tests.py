"""Isolated regression groups with source-bound, durable checkpoints."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import re
import tempfile
import fcntl
import platform
import shutil
import signal

ROOT = Path(__file__).resolve().parents[1]

def digest(data):
    return hashlib.sha256(data).hexdigest()

def dependency_preflight(files):
    """Bind known external evidence to the regression, without exposing contents."""
    names = {p.name for p in files}
    required = {}
    if 'test_native_execution_v050.py' in names:
        required['MAX_LIVE_EVIDENCE'] = ['execution-summary.json', 'events.jsonl']
    if 'test_project_controller_integration_v050.py' in names:
        for key, providers in [('OLD', ('claude', 'codex')), ('REC', ('claude', 'antigravity'))]:
            required[key] = ['approval.sqlite', 'journal.sqlite']
            for provider in providers:
                required[key] += [provider + '/' + f for f in ('scope.json', 'model-release.json')]
                leaves = ('execution.json', 'final-state.json') if key == 'OLD' and provider == 'claude' else ('project-result.json', 'record.json', 'response.json')
                required[key] += [provider + '/' + f for f in leaves]
        required['REC'].append('recovery.json')
    missing = []
    evidence = {}
    for key, paths in required.items():
        value = os.environ.get(key)
        if not value or not Path(value).is_absolute():
            missing.append(key); continue
        root = Path(value)
        hashes = {}
        for name in paths:
            path = root / name
            try:
                if not path.is_file() or path.stat().st_size == 0:
                    raise ValueError('missing evidence')
                hashes[name] = digest(path.read_bytes())
                if path.suffix == '.sqlite':
                    for suffix in ('-wal', '-journal'):
                        if Path(str(path)+suffix).exists():
                            raise ValueError('mutable evidence')
            except (OSError, ValueError):
                missing.append(key + ':' + name)
        evidence[key] = dict(path=str(root), hashes=hashes)
    for command in sorted({'git', 'bash'} if any(p.suffix == '.sh' for p in files) else set()):
        if not shutil.which(command): missing.append('command:' + command)
    if any(p.suffix == '.cjs' for p in files) and not shutil.which('node'):
        missing.append('command:node')
    return evidence, missing


def fingerprint(evidence=None):
    files = {}
    for p in sorted(ROOT.rglob('*')):
        if p.is_file() and not any(x in ('.git', '__pycache__', 'node_modules') for x in p.relative_to(ROOT).parts):
            files[str(p.relative_to(ROOT))] = digest(p.read_bytes())
    return digest(json.dumps([files, evidence, sys.version, platform.platform(), os.environ.get('PATH'), {x: shutil.which(x) for x in ('bash','node','git','gh')}], sort_keys=True).encode())

def atomic(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
        d = os.open(path.parent, os.O_DIRECTORY)
        try: os.fsync(d)
        finally: os.close(d)
    finally:
        if os.path.exists(name): os.unlink(name)

def scope_names(scope):
    if scope == 'release':
        return None
    return {
        'installation': {'test_versioned_install.py', 'test_provision_install.py', 'test_universal_bootstrap.py', 'test_universal_provision.py', 'test_bootstrap_clean_host_contract.py', 'test_node_bootstrap_guard.py', 'test_distribution_hardening.py', 'test_browser_runtime_integrity.py'},
        'project': {'test_source_graph.py', 'test_acl_compatibility.py', 'test_context_e2e.sh', 'test_context_bootstrap.sh', 'test_context_registry.py', 'test_context_operations.py', 'test_context_lifecycle.py', 'test_p2_integration.py'},
    }[scope]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--scope', choices=['release','installation','project'], default='release')
    p.add_argument('--report', required=True, type=Path)
    p.add_argument('--resume', action='store_true')
    p.add_argument('--verbose', action='store_true', help='Show one row per group instead of summary only')
    p.add_argument('--no-markers', action='store_true', help='Keep machine-readable output without copy boundaries')
    p.add_argument('--timeout', type=int, default=180)
    a = p.parse_args()
    report = a.report.resolve()
    if ROOT == report or ROOT in report.parents: p.error('report must be outside source')
    if a.timeout <= 0: p.error('timeout must be positive')
    report.parent.mkdir(parents=True, exist_ok=True)
    with open(str(report)+'.lock','a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return run(a, report)

def run(a, report):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, [ROOT/'lib', ROOT/'tests'])), PYTHONDONTWRITEBYTECODE='1')
    files = [f for f in sorted((ROOT/'tests').glob('test_*')) if f.name != 'test_all_release.sh' and f.suffix in ('.py','.sh','.cjs')]
    scope = getattr(a, 'scope', 'release')
    selected = scope_names(scope)
    if selected is not None: files = [f for f in files if f.name in selected]
    evidence, blockers = dependency_preflight(files)
    key = digest((scope + fingerprint(evidence)).encode())
    old = {}
    if report.exists():
        if not a.resume: raise SystemExit('report exists; use --resume or new path')
        previous = json.loads(report.read_text())
        if previous.get('fingerprint') == key:
            old = {r['file']:r for r in previous.get('pending_reuse', []) + previous['results'] if r['status']=='PASS'}
            for r in previous['results']:
                if r['status'] != 'PASS': old.pop(r['file'], None)
    logs = report.parent / (report.name+'.logs')
    logs.mkdir(mode=0o700, exist_ok=True)
    files = [f for f in sorted((ROOT/'tests').glob('test_*')) if f.name != 'test_all_release.sh' and f.suffix in ('.py','.sh','.cjs')]
    scope = getattr(a, 'scope', 'release')
    selected = scope_names(scope)
    if selected is not None: files = [f for f in files if f.name in selected]
    missing = ['test_secure_context_bundle.py'] if not (ROOT/'tests/test_secure_context_bundle.py').is_file() else []
    if selected is not None: missing += sorted(selected - {f.name for f in files})
    rows = []
    def save(status):
        atomic(report, json.dumps(dict(status=status, scope=scope, release_authorized=False, fingerprint=key, missing=missing, dependency_blockers=blockers, evidence_fingerprint=digest(json.dumps(evidence,sort_keys=True).encode()), expected=len(files), results=rows, pending_reuse=list(old.values())), indent=2).encode())
    if blockers or missing:
        save('BLOCKED'); print(json.dumps(dict(status='BLOCKED', dependency_blockers=blockers, missing=missing)),flush=True); return 1
    save('RUNNING')
    for f in files:
        logpath = logs / (f.name+'.log')
        prior = old.pop(f.name, None)
        if prior and logpath.is_file() and digest(logpath.read_bytes()) == prior.get('log_sha256'):
            rows.append(dict(prior, reused=True)); save('RUNNING')
            if getattr(a,'verbose',False): print(json.dumps(rows[-1]),flush=True)
            continue
        unit = False
        if f.suffix == '.py':
            tree = ast.parse(f.read_text())
            unit = any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in ast.walk(tree))
            cmd = [sys.executable,'-m','unittest','discover','-s',str(f.parent),'-p',f.name,'-v'] if unit else [sys.executable,str(f)]
        else: cmd = ['bash',str(f)] if f.suffix == '.sh' else ['node','--test',str(f)]
        try:
            with tempfile.TemporaryFile() as output:
                proc = subprocess.Popen(cmd,cwd=ROOT,env=env,stdout=output,stderr=subprocess.STDOUT,start_new_session=True)
                try: rc = proc.wait(timeout=a.timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL); proc.wait(); rc = None
                output.seek(0); log = output.read()
            count = re.search(rb'Ran (\d+) tests? in ',log) if unit else None
            passed = rc == 0 and (not unit or (count and int(count[1])>0))
            row = dict(file=f.name,status='PASS' if passed else 'BLOCKED' if rc is None else 'FAIL',returncode=rc,tests=int(count[1]) if count else None)
        except OSError as e:
            log = str(e).encode(); row = dict(file=f.name,status='BLOCKED',reason=type(e).__name__)
        atomic(logpath,log); row['log_sha256']=digest(log); row['reused']=False
        rows.append(row); save('RUNNING')
        if getattr(a,'verbose',False) or row['status']!='PASS': print(json.dumps(row),flush=True)
        if row['status'] != 'PASS': break
    ok = bool(files) and len(rows)==len(files) and all(r['status']=='PASS' for r in rows) and not missing and dependency_preflight(files)==(evidence, []) and digest((scope + fingerprint(evidence)).encode())==key
    save('PASS' if ok else 'FAIL' if any(r['status']=='FAIL' for r in rows) else 'BLOCKED')
    print(json.dumps(dict(status='PASS' if ok else 'FAIL' if any(r['status']=='FAIL' for r in rows) else 'BLOCKED', scope=scope, release_authorized=False, groups=len(rows), expected=len(files), reported_tests=sum(r.get('tests') or 0 for r in rows), reused_groups=sum(bool(r.get('reused')) for r in rows), report=str(report))),flush=True)
    return 0 if ok else 1

if __name__ == '__main__':
    marked = '--no-markers' not in sys.argv[1:]
    if marked:
        print("===== COPY OUTPUT TỪ ĐÂY =====", flush=True)
    try:
        sys.exit(main())
    finally:
        if marked:
            print("===== HẾT OUTPUT =====", flush=True)
