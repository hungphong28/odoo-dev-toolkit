"""Offline context budgeting and lossless local reuse; no execution authority."""
import copy
from secure_context_bundle import canonical, digest, verify, validate_id, validate_hash, PATTERNS
from native_execution_v050 import parse_usage

PROVIDERS = ('codex', 'claude', 'antigravity')

def budget(bundle, expected, project, task, commit, provider, limit, reserve, count):
    verify(bundle, project, task, commit, expected)
    if provider not in PROVIDERS or type(limit) is not int or type(reserve) is not int or not 0 < reserve < limit:
        raise ValueError('INVALID_BUDGET')
    n = count(canonical(bundle).decode('utf-8'))
    if type(n) is not int or n < 0: raise ValueError('INVALID_COUNT')
    return dict(provider=provider, context_tokens=n, available=limit-reserve, fits=n<=limit-reserve, bundle_sha256=expected, provider_tokens_verified=False, execution_authorized=False, external_transfer_authorized=False)

def delta(old, new, old_hash, new_hash, project, task, old_commit, new_commit):
    verify(old, project, task, old_commit, old_hash)
    verify(new, project, task, new_commit, new_hash)
    a,b=old['body'],new['body']
    if a['allowed_paths'] != b['allowed_paths']: raise ValueError('SCOPE_DRIFT')
    pool={digest(p):p for p in a['pages']}
    order=[digest(p) for p in b['pages']]
    return copy.deepcopy(dict(base=old_hash,target=new_hash,metadata={k:v for k,v in b.items() if k!='pages'},order=order,added={digest(p):p for p in b['pages'] if digest(p) not in pool}))

def restore(old, patch, old_hash, new_hash, project, task, old_commit, new_commit):
    verify(old, project, task, old_commit, old_hash)
    if patch['base']!=old_hash or patch['target']!=new_hash: raise ValueError('DELTA_DRIFT')
    pool={digest(p):p for p in old['body']['pages']}
    for k,v in patch['added'].items():
        if digest(v)!=k or k in pool: raise ValueError('PAGE_DRIFT')
        pool[k]=v
    if set(patch['added'])-set(patch['order']): raise ValueError('UNUSED_PAGE')
    body=copy.deepcopy(dict(patch['metadata'],pages=[pool[k] for k in patch['order']]))
    result=dict(body=body,bundle_sha256=new_hash)
    verify(result,project,task,new_commit,new_hash)
    if body['allowed_paths']!=old['body']['allowed_paths']: raise ValueError('SCOPE_DRIFT')
    return result

def compact(events):
    """Deduplicate identical structured events only; never summarize decisions."""
    if not isinstance(events,list) or len(events)>10000: raise ValueError('INVALID_EVENTS')
    pool={}; order=[]
    for e in events:
        if not isinstance(e,dict): raise ValueError('INVALID_EVENT')
        raw=canonical(e).decode()
        if any(p.search(raw) for p in PATTERNS.values()): raise ValueError('SENSITIVE_EVENT')
        h=digest(e); pool[h]=copy.deepcopy(e); order.append(h)
    return dict(pool=pool,order=order,events_sha256=digest(events),execution_authorized=False)

def expand(value, expected):
    if value['execution_authorized'] is not False: raise ValueError('UNEXPECTED_AUTHORITY')
    if any(digest(v)!=k for k,v in value['pool'].items()): raise ValueError('EVENT_DRIFT')
    events=[copy.deepcopy(value['pool'][k]) for k in value['order']]
    if digest(events)!=expected or value['events_sha256']!=expected: raise ValueError('EVENT_SEQUENCE_DRIFT')
    return events

def accounting(records):
    seen={}; totals={}
    for r in records:
        p=r['provider']; h=validate_hash(r['execution_id'])
        if p not in PROVIDERS or r['execution_kind']!='LIVE' or r['status']!='SUCCEEDED': raise ValueError('INVALID_EXECUTION')
        u=parse_usage(r['usage']); identity=digest(r)
        if h in seen:
            if seen[h]!=identity: raise ValueError('EXECUTION_DRIFT')
            continue
        seen[h]=identity
        t=totals.setdefault(p,dict(executions=0,input_tokens=0,output_tokens=0,known_cached_input_tokens=0,unknown_cache_executions=0))
        t['executions']+=1
        for k in ('input_tokens','output_tokens'): t[k]+=u[k]
        if u['cached_input_tokens'] is None: t['unknown_cache_executions']+=1
        else: t['known_cached_input_tokens']+=u['cached_input_tokens']
    return dict(providers=totals,executions=len(seen),quota_savings_verified=False)
