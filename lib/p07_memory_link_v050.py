"""Immutable memory projection and metadata-only synthetic handoff.

Caller holds the existing global CLI lock. No transport or grant creation.
"""
from pathlib import Path
from task_continuity import TaskStore, evidence_hash
from project_cli_v050 import read, put, private
from p07_memory_v050 import verify, registry
from native_approval_v050 import fingerprint
from native_continuity_controller_v050 import project_continuation

PROVIDERS = ('codex', 'claude', 'antigravity')
SAFE = dict(execution_authorized=False, automatic_retry=False)


def _attach(store, path, body, kind):
    state = store.read()
    refs = [x for x in state['checkpoints'] if x['evidence'] == str(path.absolute())]
    if path.exists() or path.is_symlink():
        if read(path) != body:
            raise ValueError('MEMORY_LINK_DRIFT')
    else:
        if refs:
            raise ValueError('MEMORY_LINK_MISSING')
        put(path, body)
    if refs:
        if len(refs) != 1 or refs[0]['sha256'] != evidence_hash(path):
            raise ValueError('MEMORY_LINK_DRIFT')
    else:
        store.checkpoint(kind, path, state['revision'])


def verified_receipt(root, provider, state):
    scope = read(root/provider/'scope.json')
    h = fingerprint(scope)
    if (state['scope'], state['provider'], state['task']) != (h, provider, scope['task']):
        raise ValueError('RECOVERY_SCOPE_DRIFT')
    item = state.get('jobs', {}).get(h)
    if not item or item['state'] != 'RECONCILED':
        raise ValueError('RECOVERY_NOT_VERIFIED')
    receipt = root/provider/'continuity/receipt.json'
    if item['evidence'] != str(receipt.absolute()) or evidence_hash(receipt) != item['sha256']:
        raise ValueError('RECOVERY_RECEIPT_DRIFT')
    body = read(receipt)
    names = {'scope.json','model-release.json','project-result.json','record.json','response.json'}
    if (body.get('job'),body.get('provider'),body.get('root'),body.get('synthetic_only'),body.get('execution_authorized')) != (h,provider,str(root.resolve()),True,False) or set(body['files']) != names:
        raise ValueError('RECOVERY_RECEIPT_DRIFT')
    if any(evidence_hash(root/provider/n) != v for n,v in body['files'].items()):
        raise ValueError('RECOVERY_EVIDENCE_DRIFT')
    if project_continuation(root, scope) != dict(action='CONTINUE_NEXT_GATE', **SAFE):
        raise ValueError('RECOVERY_STATE_DRIFT')
    return receipt


def event(store, directory, label):
    state = store.read()
    prior = []
    for item in state['checkpoints']:
        path = Path(item['evidence'])
        if path.name.startswith('memory-event-'):
            if evidence_hash(path) != item['sha256']:
                raise ValueError('MEMORY_EVENT_DRIFT')
            body = read(path)
            if body['event'] == label:
                prior.append(path)
    if len(prior) > 1:
        raise ValueError('MEMORY_EVENT_DUPLICATE')
    if prior:
        return prior[0]
    # Stable event name makes interruption between file write and checkpoint replayable.
    path = directory/('memory-event-'+label+'.json')
    body = dict(event=label,provider=state['provider'],scope=state['scope'],
                revision=state['revision'],jobs={k:v['state'] for k,v in state.get('jobs',{}).items()},
                execution_authorized=False)
    _attach(store,path,body,'session' if label=='RUN_INTENT' else 'decision')
    return path


def validate_links(root,provider,state):
    # Validate every previously published projection, including nested references.
    for item in state['checkpoints']:
        path = Path(item['evidence'])
        if path.name.startswith(('memory-event-', 'memory-view-','handoff-from-')):
            if evidence_hash(path)!=item['sha256']:
                raise ValueError('MEMORY_EVENT_DRIFT')
            if path.name.startswith('memory-view-') and not verify(read(path)):
                raise ValueError('MEMORY_VIEW_DRIFT')
            if path.name.startswith('handoff-from-'):
                _verify_handoff(root,provider,read(path))

def sync(root, provider, *, intent=False):
    root = private(root)
    d = root/provider/'continuity'
    store = TaskStore(d)
    state = store.read()
    base = d/'memory.json'
    initial = read(base)
    if not verify(initial) or not any(x['evidence']==str(base.absolute()) and x['sha256']==evidence_hash(base) for x in state['checkpoints']):
        raise ValueError('MEMORY_CHECKPOINT_DRIFT')
    validate_links(root,provider,state)
    if intent:
        event(store,d,'RUN_INTENT')
    state = store.read()
    if any(v['state']=='RECONCILED' for v in state.get('jobs',{}).values()):
        receipt = verified_receipt(root,provider,state)
        event(store,d,'RECOVERY_VERIFIED')
    else:
        receipt = None
    entries = {k:[Path(x['path']) for x in v] for k,v in initial.items()}
    for item in store.read()['checkpoints']:
        path = Path(item['evidence'])
        if path.name.startswith('memory-event-'):
            body = read(path)
            entries['session' if body['event']=='RUN_INTENT' else 'execution'].append(path)
        elif path.name.startswith('handoff-from-'):
            entries['task'].append(path)
    if receipt:
        entries['execution'].append(receipt)
    if (d/'process.json').exists():
        process = d/'process.json'
        if any(x['evidence']==str(process.absolute()) and x['sha256']==evidence_hash(process) for x in store.read()['checkpoints']):
            entries['session'].append(process)
    view = registry(entries)
    from task_continuity import hash_value
    path = d/('memory-view-'+hash_value(view)+'.json')
    _attach(store,path,view,'source')
    return receipt


def _handoff_body(root, source, target):
    if source not in PROVIDERS or target not in PROVIDERS or source==target:
        raise ValueError('INVALID_HANDOFF')
    s=TaskStore(root/source/'continuity').read()
    t=TaskStore(root/target/'continuity').read()
    receipt=verified_receipt(root,source,s)
    a,b=[read(root/p/'scope.json') for p in (source,target)]
    if any(a[k]!=b[k] for k in ('task','bundle_sha256','mode')) or fingerprint(b)!=t['scope'] or t['provider']!=target or t['task']!=b['task']:
        raise ValueError('HANDOFF_SCOPE_DRIFT')
    return dict(source=source,target=target,source_scope=s['scope'],target_scope=t['scope'],
                task=s['task'],receipt_sha256=evidence_hash(receipt),
                synthetic_only=True,approval_inherited=False,**SAFE)


def _verify_handoff(root,target,body):
    if body != _handoff_body(root,body['source'],target):
        raise ValueError('HANDOFF_DRIFT')


def handoff(root,source,target):
    root=private(root)
    body=_handoff_body(root,source,target)
    sync(root,source)
    d=root/target/'continuity'; store=TaskStore(d)
    # Allow replay of same metadata only while target has not been granted or started.
    if store.read().get('jobs',{}) or (root/target/'grant.json').exists() or (root/target/'workspace').exists():
        raise ValueError('HANDOFF_TARGET_ALREADY_ACTIVE')
    sync(root,target)
    path=d/('handoff-from-'+source+'.json')
    _attach(store,path,body,'decision')
    sync(root,target)
    return dict(action='HANDOFF_WAIT_APPROVAL',**body)
