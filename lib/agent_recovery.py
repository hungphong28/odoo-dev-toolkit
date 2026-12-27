"""Local recovery export: metadata only, never raw source or credentials."""
import json
from pathlib import Path
from task_continuity import evidence_hash, canonical
from shared_handoff import validate_context


def recovery_manifest(store, revision):
    state = store.read()
    store._expect_revision(state, revision)
    if store._unresolved(state):
        raise ValueError('JOB_RECONCILIATION_REQUIRED')
    records = [r for r in state.get('checkpoints', []) if r['kind']=='source']
    if not records:
        raise ValueError('SOURCE_CHECKPOINT_REQUIRED')
    record = records[-1]
    path = Path(record['evidence'])
    if path.parent.resolve() != store.root.resolve() or evidence_hash(path)!=record['sha256']:
        raise ValueError('INVALID_SOURCE_EVIDENCE')
    raw = path.read_bytes()
    import hashlib
    if hashlib.sha256(raw).hexdigest()!=record['sha256']:
        raise ValueError('SOURCE_DRIFT')
    payload = json.loads(raw)
    for key in ('project','task','baseline','scope'):
        if payload[key]!=state[key]:
            raise ValueError('CHECKPOINT_MISMATCH')
    if payload['revision'] != revision-1:
        raise ValueError('STALE_CHECKPOINT')
    context = validate_context(payload['context'])
    return dict(schema=1, revision=revision, project=state['project'], task=state['task'], baseline=state['baseline'], scope=state['scope'], source_sha256=record['sha256'], context=context, source_included=False, execution_authorized=False, external_transfer_authorized=False)
