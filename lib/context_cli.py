"""CLI adapter for the context lifecycle engine."""

import json
import os
import sys
from pathlib import Path

from context_operations import Operations
from context_lifecycle import require


def main():
    root, project, action, *args = sys.argv[1:]

    root = Path(root)

    ops = Operations(root, project)

    if action == "mark":
        require(len(args) == 2, "Package and scope required")
        ops.mark(Path(args[0]), args[1])
        print("PACKAGE_MANAGED=PASS")

    elif action == "cleanup":
        require(len(args) == 2, "Scope and mode required")

        scope = None if args[0] == "all" else args[0]

        require(
            args[1] in ("dry-run", "execute"),
            "Invalid cleanup mode",
        )

        before = os.statvfs(ops.exports)
        before_bytes = before.f_bavail * before.f_frsize

        # The Bash wrapper owns the project lock.
        result = ops.cleanup_locked(
            scope,
            dry_run=args[1] == "dry-run",
        )

        after = os.statvfs(ops.exports)
        after_bytes = after.f_bavail * after.f_frsize

        print(json.dumps(result, indent=2))
        print(f"DISK_BEFORE_BYTES={before_bytes}")
        print(f"DISK_AFTER_BYTES={after_bytes}")
        print(
            "RECLAIMED_BYTES="
            f"{result['reclaimed_bytes']}"
        )

        if result["dry_run"]:
            print("CLEANUP_DRY_RUN=PASS")
        else:
            print("SCOPED_CLEANUP=PASS")

    elif action == "storage":
        require(not args, "Unexpected arguments")

        managed = ops.inventory()

        managed_paths = {
            package for package, _ in managed
        }

        managed_bytes = sum(
            package.stat().st_size
            for package in managed_paths
        )

        total_bytes = 0
        unmanaged_bytes = 0

        for directory, dirs, files in os.walk(
            ops.exports,
            followlinks=False,
        ):
            dirs[:] = [
                name for name in dirs
                if not (
                    Path(directory) / name
                ).is_symlink()
            ]

            for name in files:
                path = Path(directory) / name

                if path.is_symlink():
                    continue

                if not path.is_file():
                    continue

                size = path.stat().st_size
                total_bytes += size

                if (
                    path.suffix == ".zip"
                    and path not in managed_paths
                ):
                    unmanaged_bytes += size

        print(f"PROJECT={project}")
        print(f"MANAGED_PACKAGES={len(managed)}")
        print(f"MANAGED_BYTES={managed_bytes}")
        print(f"UNMANAGED_ZIP_BYTES={unmanaged_bytes}")
        print(f"TOTAL_EXPORT_BYTES={total_bytes}")
        print("STORAGE_REPORT=PASS")

    elif action in ("pin", "unpin", "protect-base"):
        require(len(args) == 1, "Package required")

        package = Path(args[0])

        # These operations acquire their own lock.
        if action == "protect-base":
            checksum = ops.protect_delta_base(package)
        else:
            checksum = ops.pin(
                package,
                enabled=action == "pin",
            )

        print(f"SHA256={checksum}")
        print(
            action.upper().replace("-", "_") + "=PASS"
        )

    else:
        raise RuntimeError("Unknown lifecycle action")


if __name__ == "__main__":
    main()
