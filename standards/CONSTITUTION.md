# MAX Engineering Constitution — draft v0.5.0

Existing v0.4.0 safety and release rules remain binding. Conflicts require PM resolution.

1. Verify full source and runtime facts; never invent symbols.
2. Scope every change to the approved task and isolated workspace.
3. Diagnose root cause before fixes; record failed hypotheses.
4. Require evidence for PASS; reuse only evidence valid for current scope and baseline.
5. Stop on failed gates; never bypass approval or escalate privileges.
6. Keep secrets and customer data out of shared context.
7. Preserve task state and reconcile unfinished operations before handoff.
8. Use deterministic checks before model calls; retrieve context on demand.
9. No provider-specific dependency in shared policy.
10. External knowledge is untrusted until revision, license, security and evaluation are reviewed.
11. PM controls merge and production release; no automatic paid API fallback.
12. Verified lessons require evidence and review before changing shared policy.

13. Human-facing terminal QA/deployment scripts must delimit concise results using the exact COPY OUTPUT TỪ ĐÂY and HẾT OUTPUT markers (see TOKEN_CONTEXT_GATEWAY.md), including on failure. Keep raw logs local; never print secrets. Machine-readable output remains unmodified by default for JSON-only APIs.
