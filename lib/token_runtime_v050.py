"""Read-only runtime context preflight and historical accounting."""
import hashlib,json,sqlite3
from contextlib import closing
from pathlib import Path
from token_context_v050 import accounting,delta,restore,compact,expand,digest
from project_live_v050 import SyntheticContext,plan_for

def preflight(provider):
    f=SyntheticContext(); f.setUp(); b=f.bundle; h=b['bundle_sha256']
    args=(h,h,f.project,f.task,f.commit,f.commit)
    patch=delta(b,b,*args)
    if restore(b,patch,*args)!=b: raise ValueError('CONTEXT_DRIFT')
    scope,prompt=plan_for(provider)
    raw=prompt.encode('utf-8')
    if len(raw)>524288 or hashlib.sha256(raw).hexdigest()!=scope['prompt_sha256']: raise ValueError('PROMPT_DRIFT_OR_LIMIT')
    events=[dict(provider=provider,prompt_sha256=scope['prompt_sha256'],bundle_sha256=h)]
    if expand(compact(events),digest(events))!=events: raise ValueError('EVENT_DRIFT')
    return dict(provider=provider,prompt_bytes=len(raw),prompt_sha256=scope['prompt_sha256'],bundle_sha256=h,local_delta_added_pages=len(patch['added']),execution_authorized=False,provider_tokens_verified=False)

def ledger_records(path):
    p=Path(path)
    if not p.is_file() or p.is_symlink() or any(Path(str(p)+s).exists() for s in ('-wal','-journal')): raise ValueError('UNSAFE_LEDGER')
    with closing(sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        if db.execute('pragma integrity_check').fetchone()!=('ok',): raise ValueError('LEDGER_INTEGRITY')
        return [json.loads(r[0]) for r in db.execute('select payload from executions')]

def historical(paths,expected):
    result=accounting([r for p in paths for r in ledger_records(p)])
    if result['executions']!=expected: raise ValueError('EXECUTION_COUNT_DRIFT')
    return result
