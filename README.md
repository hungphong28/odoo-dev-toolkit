# Odoo DEV Toolkit

Version 0.5.0

Reusable Git workspace management for Odoo Community projects
running on one or many DEV servers.

## Architecture

- LOCAL: independent coding worktree
- DEV: integration runtime (`dev`)
- PILOT: separately tested release (`pilot`)
- PROD: approved release (`main`)

LOCAL can be on the same VPS as DEV. The running Odoo and
Bridge must never mount LOCAL as their active source.

## Install

Clone the repository using an authorized GitHub SSH identity,
then run:

    PREFIX=$(mktemp -d /opt/max-toolkit-install-qa.XXXXXX)
    sudo chmod 755 "$PREFIX"
    sudo bash install.sh --qa-prefix "$PREFIX" --manifest /path/to/source-manifest.json

Versioned QA installation only. Production activation requires separate release approval.

## Commands

    max-workspace discover
    max-workspace init-all
    max-workspace init /opt/project-dev/source
    max-workspace check
    max-workspace task /opt/workspaces/project/project task/example

The discovery command handles common `/opt/*-dev` and
`/opt/*-staging` layouts. Other Git roots can be passed to init.

## Git workflow

For projects adopting the approved DEMO_PROJECT workflow:

1. Create task/fix from latest origin/main in LOCAL.
2. Develop, validate, commit and push task/fix.
3. Independently integrate into dev for DEV testing.
4. Independently review and integrate approved task into pilot.
5. Record Pilot PASS and receive release approval.
6. PR pilot into main.
7. Backup, deploy main and record PROD PASS.

Never merge all dev into pilot or main.
Main and pilot use protected Pull Requests.

Critical production hotfixes use hotfix/* from main,
with review and subsequent back-integration into pilot and dev.

## Safety

This toolkit does not change runtime branches, Docker, Odoo,
PostgreSQL, Zalo sessions, production systems or remote
application repositories.

It does not automatically deploy or merge code.

No PASS status is claimed without verification.


## Multi-project discovery testing

By default, discovery inspects conventional paths under `/opt`.

For isolated tests or custom discovery locations:

    MAX_DISCOVERY_ROOT=/path/to/projects max-workspace discover

The same variable also applies to `init-all`.

## Task tracking

New `task/*` and `fix/*` branches start from `origin/main`
using `--no-track`. They do not inherit `origin/main` as
their upstream branch.

Push explicitly with:

    git push -u origin task/your-feature

## Automated tests

    bash tests/test_workspace_e2e.sh

Tests use temporary Git repositories and must not modify
real Odoo runtimes.

## Project context

See [Context Standard](docs/CONTEXT_STANDARD.md) for the optional max-context CLI.

## Project context operations

Use max-project-context for configured private projects.
See docs/CONTEXT_STANDARD.md for setup and usage.

## Unified Project Operations — v0.3.0

max-project-context discover
max-project-context list
max-project-context status PROJECT
max-project-context register PROJECT --repo PATH --context PATH --groups FILE
max-project-context export PROJECT core
max-project-context export PROJECT custom
max-project-context export PROJECT full
max-project-context latest PROJECT custom
max-project-context storage PROJECT
max-project-context cleanup PROJECT --dry-run
max-project-context cleanup PROJECT
max-project-context cleanup-all --dry-run
max-project-context cleanup-all
max-project-context pin PROJECT PACKAGE
max-project-context unpin PROJECT PACKAGE
max-project-context protect-base PROJECT PACKAGE
max-project-context delta PROJECT PREVIOUS CURRENT

Successful exports retain the latest managed package
for each scope, plus pinned packages and protected
delta bases.

Unmanaged legacy packages are not automatically deleted.
External delta bases must be explicitly protected.

See docs/CONTEXT_LIFECYCLE.md and
prompts/MASTER_PROMPT_VI.txt.

## Browser QA (v0.4.0)

GitHub CLI (`gh`) is mandatory on LOCAL/DEV. On a new VPS install it if
missing, authenticate with `gh auth login --hostname github.com`, and verify
repository permissions. Do not overwrite existing GitHub identity or credentials.

The shared runtime uses Playwright 1.66.0 / pinned Chromium, a non-root QA
account and the Chromium sandbox. See [Browser QA](docs/BROWSER_QA.md).


### Local context and output optimization

See [Token/context gateway](TOKEN_CONTEXT_GATEWAY.md) for compact command
evidence, local FTS5 search, static Python relationship candidates and
on-demand skill loading.
