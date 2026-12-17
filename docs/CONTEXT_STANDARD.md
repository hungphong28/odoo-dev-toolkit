# Project context
Python 3.9+, Git. Keep context outside source repositories, private to each project.

- `max-context init /private/project-context`
- Fill the generated TXT sections with verified decisions and pending work.
- `max-context checkpoint /private/project-context --repo /path/repo --phase P1 --evidence /private/qa.log`
- `max-context handoff /private/project-context --repo /path/repo --scope full --output /private/handoff.zip`
- Optional `--groups /private/groups.json` with explicit repository-relative prefixes, e.g. `{"custom":["addons/custom"],"third_party":["vendor"],"platform":["enterprise"]}`. Unmatched paths are unclassified. Custom scope excludes unmatched paths.
- `max-context validate /private/handoff.zip`
- `max-context diff /private/new.zip --previous /private/old.zip`
- `max-context delta /private/new.zip --previous /private/old.zip --output /private/delta.zip`
- `max-context apply /private/delta.zip --previous /private/old.zip --output /private/restored.zip`

Exports committed Git blobs only, not working-tree changes. Review SKIPPED.json, pending sections and all exported content before sharing. Secret filtering is heuristic, not a guarantee. Delta is component-level, requires exact base ZIP. Never commit project context or customer exports to this public repository. Checkpoint records evidence hash, not independent QA certification. No runtime changes.

## Project bootstrap and operations

An optional 00_BOOTSTRAP.txt in the private context directory
is exported as context/00_BOOTSTRAP.txt and included in checksums.
The original generic BOOTSTRAP.txt remains for compatibility.

Project configuration lives under:
MAX_PROJECT_CONTEXT_ROOT/config/PROJECT/
(default root: /opt/max-project-context).

Each project requires:
- repo: absolute Git repository path.
- context: absolute private context directory path.
- groups.json: explicit source classification.

Operations:
- max-project-context list
- max-project-context status PROJECT
- max-project-context export PROJECT core|custom|full
- max-project-context checkpoint PROJECT PHASE EVIDENCE
- max-project-context latest PROJECT core|custom|full

Latest pointers are updated only after successful package validation.
Project configuration and customer context must remain private.
