# Native Provider Runtime — Verified Engineering Lessons

## Evidence

P06145 live Codex checkpoint:
Verified private synthetic acceptance checkpoint.

## Verified findings

- Node.js HTTPS success does not establish native CLI TLS success.
- The tested Docker image lacked a filesystem CA trust store.
- Read-only host CA bundle provisioning resolved the observed
  native Codex execution failure.
- Bidirectional transport must preserve TCP half-close.
- Native JSONL usage is the source of measured token accounting.
- Cached input tokens are not a subscription quota estimate.
- Execution evidence must be imported idempotently.
- Synthetic policy tests must not be reported as live failover.

## Required runtime controls

- No automatic paid API fallback.
- No execution without scoped authorization.
- No failover while a previous job remains active.
- Reconcile uncertain side effects before retry or failover.
- Do not inherit authorization from completed live jobs.
- Keep TLS certificate verification enabled.

## Remaining verification

- Claude and Gemini live authentication and execution.
- Integration with the existing Toolkit continuity interfaces.
- Live cross-provider handoff.
- Production security hardening.
- Real Odoo project context benchmark.
