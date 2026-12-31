# Shared browser QA — v0.4.0

One runtime per DEV VPS, one browser job at a time, no persistent customer profile.
Playwright provides browser automation; CDP supplies Chromium-specific performance
and heap metrics. No MCP server, public debugging port or browser daemon.

## New VPS

Precheck existing toolkit, Git/GH, Node >=20, RAM, disk, Docker and runtime
state. On Ubuntu/Debian, if `gh` is absent, review `apt-get -s install gh` then
install with `apt-get install gh`. Authenticate with `gh auth login --hostname
github.com` only when `gh auth status` fails. Verify repository permissions
for the authorized account; never print tokens or overwrite working credentials.
Install the approved toolkit revision with `bash install.sh`.

If runtime is missing, run `max-browser-provision --prepare`; this creates the
separate QA user and pinned runtime. It stops if native libraries are missing.
Review host package impact and run `max-browser-provision --install-deps` only in
an approved maintenance window. This operation can update host libraries; the
needrestart list mode is used but package scripts may still affect host services.
The exact Chromium executable receives an AppArmor userns profile if required.
No global AppArmor/sysctl changes, no root browser, no --no-sandbox. Existing
runtime files are reused; conflicting versions or profiles block rather than
being overwritten. For an existing runtime run `max-browser-provision --check`.
The provision check also requires readable Fontconfig configuration and a fallback
font for the QA identity. On minimal Ubuntu/Debian VPSs, review and install
`fontconfig fonts-liberation fonts-dejavu-core` in an approved maintenance window
if the font check blocks. Missing fonts can crash Chromium even when shared
libraries resolve. Do not disable the sandbox to fix font failures.

Run `max-browser-qa --synthetic` to verify actual sandboxed launch, loopback hidden login form, session RPC authentication, DB/version assertions, UI interaction, screenshot, trace, network and CDP.

## DEV project target

Operator confirms the DEV hostname and database, from deployment evidence, and
creates root-owned mode-0600 `/opt/max-project-context/config/PROJECT/browser.json`.
Example (replace placeholders with verified DEV values, not production):

```json
{"environment":"dev","url":"https://dev.example.invalid","database":"example_dev","odoo_version":18,"checks":[{"path":"/odoo","selector":".o_web_client"}]}
```

- `max-browser-qa PROJECT`: login page availability and presence of form fields only; DB/version verification PENDING. Hidden/custom website login forms are not treated as a failed backend login.
- `max-browser-qa PROJECT --login`: prompts on the local terminal; verifies actual
  Odoo session UID, DB, major version, and configured read-only visibility/text checks.
  Authentication calls the standard Odoo session RPC directly over HTTPS, with
  redirects disabled, then opens the authenticated backend web client in the same
  browser context. It does not test interactive custom website login or bypass
  MFA: if the RPC cannot authenticate the account, the job stops.
- `--checkpoint`: authenticated technical evidence only; never a business UAT or release decision.
- `--screenshot`: explicit opt-in to private screenshot; never export it without review.

Each run has a fresh HOME/profile, sanitized aggregate JSON, SHA256 manifest,
private checkpoint directory, bounded timeout and cleanup. Login credentials are
sent via stdin to the browser subprocess; never put them in args, source, logs,
config or shell history. Real authenticated trace is disabled. Synthetic trace
contains only fixture data. HTTPS verification stays enabled. Cross-origin traffic
and unknown POST routes/RPC methods are denied, as are service workers and
WebSockets. Standard Odoo addon static assets, localized login URLs and website
translations use bounded, same-origin GET rules. Explicit Google Fonts CSS and
Google Maps embed frames are replaced locally with inert placeholders, and
counted separately; no external request is made by those route handlers. These
resources are out of scope, so this is not a full website visual test. Exact
mail startup/read endpoints are permitted only after verifying the session.
The browser route policy is not a network firewall; server-side behavior and
redirects must be considered in deployment isolation. This conservative smoke policy can block legitimate Odoo addons or
backend startup; investigate and approve exact required routes/methods before
widening it. It is not a proof of zero server-side writes: login/session and reads
can have server side effects. Use only a dedicated authorized DEV QA account.
The target config is an operator attestation, not automatic host discovery; never
point it at PROD. For business mutation tests use separate project-approved DEV
QA scenarios with explicit data isolation and rollback; the generic CLI does not
run arbitrary uploaded JavaScript or destructive scenarios.

Keep all QA evidence private, outside source repositories. Do not export raw
screenshots/traces or credentials into the context packages. Retain evidence
per approved policy. Report failures without promoting them to PASS.

The runtime requires systemd: each job uses a transient service with a dedicated
cgroup (maximum 1.5 GiB RAM, one CPU equivalent, 256 tasks, bounded runtime).
No permanent browser service is installed. This lets systemd terminate detached
Chromium descendants on job timeout. The next job starts with a new profile.

## Project-specific read RPC exceptions

After reviewing the current source, the root operator can add an optional `read_rpc`
object to the private project `browser.json`, for example:

```json
{"source_commit":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","methods":[{"model":"custom.demo","method":"get_status"}]}
```

The example is the value of `read_rpc`, not an entire browser configuration.
Use the actual reviewed DEV Git commit, not the example hash. Only explicitly
approved `get_*` model/method pairs are permitted, after verified authentication,
with no positional arguments and at most a context keyword. Other projects
and pre-auth requests remain denied; no wildcard or write method is enabled.
The source must be clean and its HEAD must exactly match `source_commit` before
any browser job using the exception. Review the implementation and update the
commit after changes; a method name is not proof that a method is read-only.
This is a project-local operator attestation, not a replacement for ACLs or
server-side transaction isolation. Do not approve automatic guide-progress
updates, creates, actions or other mutations as read exceptions.

## Project-specific external image omissions

The private root-owned project `browser.json` may contain an optional
`image_omissions` list (maximum 32 unique exact HTTPS origin/path strings).
Example: `"image_omissions":["https://assets.example.invalid/icons/help.svg"]`.
No query, fragment, credentials, wildcard, same-origin URL or encoded path
separator/traversal is accepted. Query strings on matching browser requests are
ignored only when matching an approved local omission, never to allow network
access. Matching GET image requests are fulfilled with a transparent local SVG;
other resource types, unlisted URLs and methods remain blocked. Image omissions
are counted separately; this is not a visual UAT. Same-origin GET/HEAD on known
Odoo image routes supports narrowly allowed encoded filename spaces, parentheses
and commas. All other route and RPC policies are unchanged.
