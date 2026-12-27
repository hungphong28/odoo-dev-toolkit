"""Local-only routing integration. Never launches a provider or exports source."""
from agent_route import route
from shared_handoff import prepare, validate_context
from shared_worktree import checkpoint_worktree


def transition(store, root, scope, revision, event, statuses, *, context,
               retries=0, execution_state='unknown', effects_reconciled=False,
               approval_pending=False, binary_paths=()):
    state = store.read()
    store._expect_revision(state, revision)
    if event.get('provider') != state['provider']:
        raise ValueError('PROVIDER_MISMATCH')
    decision = route(event, statuses, retries=retries,
                     execution_state=execution_state,
                     effects_reconciled=effects_reconciled and not store._unresolved(state),
                     approval_pending=approval_pending)
    action = decision['action']
    if action not in ('PROPOSE_HANDOFF', 'PREPARE_MANUAL_RECOVERY'):
        return decision
    context = validate_context(context)
    if action == 'PROPOSE_HANDOFF':
        result = prepare(store, root, scope, revision, decision['target'],
                         decision['reason'], context=context, binary_paths=binary_paths)
    else:
        result = checkpoint_worktree(store, root, scope, revision,
                                     context=context, binary_paths=binary_paths)
    return dict(decision, checkpoint=result, external_transfer_authorized=False)
