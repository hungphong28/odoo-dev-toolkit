# Context Lifecycle Standard

## Retention

Each registered project retains the latest validated
CORE, CUSTOM and FULL package.

Additional packages must be preserved when pinned,
referenced by a managed delta, or required by an
explicit retention policy.

Original project context, checkpoints, QA evidence,
deployment backups and business data are excluded
from automatic package cleanup.

## Export transaction

1. Acquire the project lock.
2. Verify repository baseline and clean working tree.
3. Create a private staging directory.
4. Export the requested scope.
5. Validate archive integrity, manifest and checksum.
6. Verify project bootstrap and baseline.
7. Publish the latest pointer atomically.
8. Identify eligible obsolete managed packages.
9. Protect pinned packages and delta dependencies.
10. Remove eligible packages within the project scope.
11. Record storage usage and cleanup results.

Failed exports must preserve the previous valid package
and latest pointer.

Unknown packages and legacy exports must not be
automatically deleted.

## Safety

Never follow symlinks during cleanup.
Never delete outside the managed export directory.
Never delete another project's package.
Never delete a package with unresolved dependencies.

Dry-run must not delete or modify packages.

External delta dependencies require explicit base
package protection before automatic cleanup.

A checksum verifies integrity, not business completeness.

## Acceptance

CONTEXT_EXPORT=PASS
PACKAGE_INTEGRITY=PASS
LATEST_POINTER=PASS
DELTA_DEPENDENCY_PROTECTION=PASS
SCOPED_CLEANUP=PASS
CONTEXT_LIFECYCLE=PASS
