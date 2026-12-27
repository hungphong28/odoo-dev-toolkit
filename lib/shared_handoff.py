"""Revision-bound local handoff; never grants execution authority."""
from shared_worktree import checkpoint_worktree, restore_worktree


def validate_context(context):
    from task_continuity import canonical
    from secure_context_bundle import PATTERNS
    fields = {'objective', 'decisions', 'completed', 'pending', 'issues', 'tests', 'reviews', 'next_action'}
    if not isinstance(context, dict) or set(context) != fields:
        raise ValueError('SHARED_CONTEXT_FIELDS_REQUIRED')
    for key, value in context.items():
        if key in ('objective', 'next_action'):
            if not isinstance(value, str) or not value.strip(): raise ValueError('SHARED_CONTEXT_TEXT_REQUIRED')
        elif not isinstance(value, list) or any(not isinstance(x,str) or not x.strip() for x in value):
            raise ValueError('SHARED_CONTEXT_LIST_REQUIRED')
    raw = canonical(context)
    if len(raw) > 65536 or any(p.search(raw.decode()) for p in PATTERNS.values()):
        raise ValueError('SHARED_CONTEXT_REJECTED')
    return context


def prepare(store, root, scope, revision, provider, reason, *, context=None, binary_paths=()):
    result = checkpoint_worktree(store, root, scope, revision, handoff=(provider, reason), binary_paths=binary_paths, context=validate_context(context) if context is not None else None)
    return result


def receive(store, repository, destination, scope, revision, provider):
    state = store.read()
    store._expect_revision(state, revision)
    if state['provider'] != provider:
        raise ValueError('PROVIDER_MISMATCH')
    result = restore_worktree(store, repository, destination, scope, revision)
    with store.lock():
        state = store._load()
        store._expect_revision(state, revision)
        context = store._resume(state)
    if context['provider'] != provider:
        raise ValueError('PROVIDER_MISMATCH')
    return dict(result, provider=provider, context=context)
