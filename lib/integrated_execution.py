"""Offline evidence reconciliation; never launches providers."""
from native_execution_v050 import import_codex_evidence
from provider_engine import classify, decide, ProviderStatus


def reconcile(store, ledger, record, expected_revision):
    """Ledger first, task reference second. Retry repairs interrupted writes."""
    with store.lock():
        state = store._load()
        if state['status'] != 'active' or state['provider'] != record['provider']:
            raise ValueError('Task/provider mismatch')
        refs = state.setdefault('native_executions', {})
        key = record['execution_id']
        if key in refs:
            if refs[key] != record['events_sha256']:
                raise ValueError('Evidence conflict')
            ledger.ingest(record)
            return 'REUSED'
        if state['revision'] != expected_revision:
            raise ValueError('Stale task revision')
        ledger.ingest(record)
        refs[key] = record['events_sha256']
        state['revision'] += 1
        store._save(state)
        return 'LINKED'


def continuation(store, event, readiness, *, retries=0, execution_state='unknown', effects_reconciled=False, approval_pending=False, attempted=()):
    with store.lock():
        state = store._load()
        if state['status'] != 'active' or event.get('provider') != state['provider']:
            raise ValueError('Task/provider mismatch')
        statuses = {}
        for name, info in readiness.items():
            eligible = all(info.get(k) is True for k in ('authenticated','live_verified','execution_authorized','scope_compatible','available')) and info.get('billing_mode') == 'SUBSCRIPTION' and name not in attempted
            statuses[name] = ProviderStatus(installed=eligible, authenticated=eligible, adapter_verified=eligible, quota_available=eligible, approved=eligible)
        return decide(state['provider'], classify(event), statuses, retries, execution_state, effects_reconciled, approval_pending)
