# Local output and context optimization (RC2 candidate)

This is opt-in, local-only tooling, not an automatic Claude plugin or a
replacement for the existing sandbox. No new MCP server, hooks, or vendor
dependencies are installed. SQLite must include FTS5.

## Minimal output workflow

A task-specific, operator-owned private directory is required. Use a real Git
commit (not a moving branch), and a unique task identifier. For example:

```sh
umask 077
STORE=$(mktemp -d)
mkdir -m 700 "$STORE/logs"
COMMIT=$(git rev-parse HEAD)
rc=0
git status --porcelain >"$STORE/logs/status.log" 2>&1 || rc=$?
max-agent output record --store "$STORE" --project demo --task check \
  --commit "$COMMIT" --kind git --log status.log --exit-code "$rc"
```

Successful commands expose metadata, actual exit status, counts and SHA256
only. Failure output is bounded and redacted heuristically. The record
command returns the supplied exit code; a zero exit code does not establish
business or production acceptance. Raw logs remain untouched in the store.
To investigate on demand:

```sh
max-agent output search --store "$STORE" --project demo --task check \
  --commit "$COMMIT" --query 'failed assertion' --max-bytes 2048
```

Use ordinary words (AND search); no arbitrary SQL. The index is private and
bounded to 25,000 rows / 64 MiB, and individual logs to 8 MiB. Do not ingest
credentials, customer data, DB dumps, or arbitrary unreviewed files. Redaction
is heuristic, not a data-loss prevention guarantee. Do not transfer the log
or index; dispose of it according to the project's retention policy.
For larger logs, retain raw evidence locally and use the existing bounded
context optimizer or split deliberately. No automatic retry is added.

## Source graph and skills

The existing incremental Odoo graph additionally indexes Python syntactic
import and call candidates. Use `python3 -B lib/source_graph.py relations DB QUERY`
with an optional byte budget. Calls are not resolved runtime edges; dynamic
dispatch, other languages and true cross-language resolution are not covered.
Existing context lookups exclude these new candidate kinds.

`max-agent skill --tag odoo --risk low --name max-odoo-source` loads only one
selected skill, with a bounded file size and SHA256. This does not authorize
execution or load all 30 skills into a system prompt.

`python3 -B tests/run_release_tests.py --report /private/path/regression.json`
prints only a summary and failing rows by default. Use `--verbose` for
per-group output. Reports and per-group logs remain available. Pass evidence
must still meet the existing runner's source/dependency checks.

The gateway does not automatically intercept manually pasted ChatGPT
terminal output. Adopt the compact record/search workflow at the caller.
Byte reductions are not measured model token reductions.

## Standard copy boundaries
Human-facing release QA defaults to:
```text
===== COPY OUTPUT TỪ ĐÂY =====
<compact result / sanitized error / evidence path>
===== HẾT OUTPUT =====
```
The runner emits both boundaries even when argument validation fails. Use
`--no-markers` for JSON consumers or when an outer script owns the markers.
For external commands with already compact and reviewed output:
```bash
source /path/to/toolkit/lib/terminal_output.sh
max_copy_run bash compact-qa.sh
```
The wrapper preserves the command exit code; it does not sanitize raw output.
For custom multi-step scripts, use an EXIT trap to print the closing marker
even on FAIL. Keep raw logs local; never echo credentials or unreviewed data.
Do not automatically wrap machine-readable JSON APIs or nested invocations.
Existing scripts need to adopt the helper or standard explicitly; the toolkit
does not intercept arbitrary terminal sessions.
