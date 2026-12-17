"""Locked operations for managed context retention."""

import fcntl
import json
import os
import stat
import tempfile

from contextlib import contextmanager
from pathlib import Path

from context_lifecycle import (
    Lifecycle,
    digest,
    regular,
    require,
    safe_directory,
    validate_archive,
)


@contextmanager
def project_lock(config, blocking=True):
    config = safe_directory(Path(config))

    path = config / ".operations.lock"

    fd = os.open(
        path,
        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
        0o600,
    )

    try:
        info = os.fstat(fd)

        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1,
            "Unsafe project lock",
        )

        flags = fcntl.LOCK_EX

        if not blocking:
            flags |= fcntl.LOCK_NB

        fcntl.flock(fd, flags)

        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)

    finally:
        os.close(fd)


def atomic_json(path, value):
    path = Path(path)

    safe_directory(path.parent)

    if path.exists() or path.is_symlink():
        require(regular(path), "Unsafe registry")

    fd, temporary = tempfile.mkstemp(
        prefix=".registry-",
        dir=path.parent,
    )

    try:
        with os.fdopen(
            fd, "w", encoding="utf-8"
        ) as stream:
            json.dump(
                value, stream, sort_keys=True
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary, path)

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Operations(Lifecycle):

    def pin(self, package, enabled=True):
        with project_lock(self.config):
            package = self.package_path(package)

            validate_archive(package)

            checksum = digest(package)
            registry = self.config / "PINS.json"

            self.protected()

            if registry.exists():
                values = set(json.loads(
                    registry.read_text()
                ))
            else:
                values = set()

            if enabled:
                values.add(checksum)
            else:
                values.discard(checksum)

            atomic_json(
                registry, sorted(values)
            )

            return checksum

    def protect_delta_base(self, package):
        with project_lock(self.config):
            package = self.package_path(package)

            validate_archive(package)

            checksum = digest(package)
            registry = (
                self.config / "DELTA_BASES.json"
            )

            self.protected()

            if registry.exists():
                values = set(json.loads(
                    registry.read_text()
                ))
            else:
                values = set()

            values.add(checksum)

            atomic_json(
                registry, sorted(values)
            )

            return checksum

    def cleanup(self, scope=None, dry_run=True):
        with project_lock(self.config):
            return self.cleanup_locked(
                scope, dry_run
            )

    def cleanup_locked(
        self, scope=None, dry_run=True
    ):
        """
        Caller must hold the project lock.
        No recursive directory deletion.
        """

        candidates = self.plan(scope)

        result = {
            "dry_run": dry_run,
            "candidates": candidates,
            "deleted": [],
            "reclaimed_bytes": 0,
        }

        if dry_run:
            return result

        for item in candidates:

            current = {
                row["package"]: row
                for row in self.plan(scope)
            }

            require(
                current.get(item["package"]) == item,
                "Cleanup plan changed",
            )

            package = self.package_path(
                item["package"]
            )

            require(
                digest(package) == item["sha256"],
                "Package changed before cleanup",
            )

            directory = package.parent

            fd = os.open(
                directory,
                os.O_RDONLY
                | os.O_DIRECTORY
                | os.O_NOFOLLOW,
            )

            try:
                info = os.fstat(fd)
                actual = directory.lstat()

                require(
                    (info.st_dev, info.st_ino)
                    == (actual.st_dev, actual.st_ino),
                    "Directory changed",
                )

                allowed = {
                    package.name,
                    "MANAGED.json",
                    "SHA256SUMS.txt",
                }

                entries = set(os.listdir(fd))

                require(
                    entries <= allowed
                    and package.name in entries
                    and "MANAGED.json" in entries,
                    "Unexpected directory contents",
                )

                for name in entries:
                    entry = os.stat(
                        name,
                        dir_fd=fd,
                        follow_symlinks=False,
                    )

                    require(
                        stat.S_ISREG(entry.st_mode)
                        and entry.st_nlink == 1,
                        "Unsafe cleanup entry",
                    )

                # Remove management marker first.
                # An interrupted cleanup leaves an
                # unmanaged directory, never an
                # automatically trusted package.

                os.unlink(
                    "MANAGED.json", dir_fd=fd
                )

                os.unlink(
                    package.name, dir_fd=fd
                )

                if "SHA256SUMS.txt" in entries:
                    os.unlink(
                        "SHA256SUMS.txt",
                        dir_fd=fd,
                    )

            finally:
                os.close(fd)

            directory.rmdir()

            result["deleted"].append(
                item["package"]
            )

            result["reclaimed_bytes"] += (
                item["bytes"]
            )

        return result
