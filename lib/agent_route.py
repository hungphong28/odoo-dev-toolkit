"""Conservative routing for ChatGPT-led tasks; no execution authority."""
from provider_engine import decide, classify, ProviderStatus


def route(event, statuses, *, retries=0, execution_state='unknown', effects_reconciled=False, approval_pending=False):
    current = event.get('provider')
    if current not in ('claude', 'gemini', 'antigravity'):
        raise ValueError('UNSUPPORTED_EXECUTOR')
    if any(not isinstance(s, ProviderStatus) for s in statuses.values()):
        raise ValueError('INVALID_STATUS')
    # One-way chain; never loop to an exhausted earlier executor.
    candidates = {'antigravity': statuses['antigravity']} if current == 'claude' and 'antigravity' in statuses else {}
    error = classify(event)
    result = decide(current, error, candidates, retries, execution_state, effects_reconciled, approval_pending)
    if result['action'] == 'WAIT' and error in ('confirmed_quota', 'provider_unavailable'):
        result.update(action='PREPARE_MANUAL_RECOVERY', target=None, reason='No eligible downstream executor; local recovery only')
    return result
