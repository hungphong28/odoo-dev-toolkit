"""Conservative retention for explicitly managed context packages."""

import hashlib
import json
import re
import stat
import zipfile
from pathlib import Path


SCOPES = {"core", "custom", "full"}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def regular(path):
    return (
        not path.is_symlink()
        and path.is_file()
        and stat.S_ISREG(path.lstat().st_mode)
        and path.stat().st_nlink == 1
    )


def safe_directory(path):
    require(path.is_absolute(), "Absolute path required")

    for parent in (path, *path.parents):
        require(not parent.is_symlink(), "Symlink directory")

    require(path.is_dir(), "Directory missing")
    return path.resolve(strict=True)


def validate_archive(package):
    require(regular(package), "Unsafe package")

    with zipfile.ZipFile(package) as archive:
        names = archive.namelist()

        require(
            len(names) == len(set(names)),
            "Duplicate archive entries",
        )
        require(
            archive.testzip() is None,
            "Archive CRC failed",
        )

        manifest = json.loads(
            archive.read("SHA256.json")
        )

        require(
            set(manifest) == set(names) - {"SHA256.json"},
            "Manifest mismatch",
        )

        for name, expected in manifest.items():
            actual = hashlib.sha256(
                archive.read(name)
            ).hexdigest()

            require(
                actual == expected,
                "Archive checksum mismatch",
            )

        return json.loads(
            archive.read("BASELINE.json")
        )


class Lifecycle:

    def __init__(self, root, project):
        require(
            re.fullmatch(
                r"[a-z0-9][a-z0-9_-]*", project
            ),
            "Invalid project",
        )

        self.root = safe_directory(Path(root))
        self.project = project

        self.exports = safe_directory(
            self.root / "exports" / project
        )

        self.config = safe_directory(
            self.root / "config" / project
        )

    def package_path(self, package):
        package = Path(package)

        require(
            package.is_absolute(),
            "Absolute package path required",
        )

        require(
            package.parent.parent == self.exports,
            "Package outside project scope",
        )

        safe_directory(package.parent)

        require(
            regular(package),
            "Unsafe package file",
        )

        return package

    def mark(self, package, scope):
        require(scope in SCOPES, "Invalid scope")

        package = self.package_path(package)

        require(
            package.name ==
            f"{self.project.upper()}_CONTEXT_{scope.upper()}.zip",
            "Unexpected package name",
        )

        meta = validate_archive(package)

        require(
            meta["scope"] == scope,
            "Package scope mismatch",
        )

        marker = package.parent / "MANAGED.json"

        record = {
            "schema": 1,
            "project": self.project,
            "scope": scope,
            "package": package.name,
            "sha256": digest(package),
        }

        with marker.open("x", encoding="utf-8") as f:
            json.dump(record, f, sort_keys=True)
            f.write("\n")

        return record

    def inventory(self):
        records = []

        for directory in sorted(self.exports.iterdir()):
            if directory.is_symlink():
                continue

            if not directory.is_dir():
                continue

            marker = directory / "MANAGED.json"

            if not regular(marker):
                continue

            record = json.loads(
                marker.read_text(encoding="utf-8")
            )

            require(
                record["schema"] == 1
                and record["project"] == self.project
                and record["scope"] in SCOPES,
                "Invalid management marker",
            )

            expected = (
                f"{self.project.upper()}_CONTEXT_"
                f"{record['scope'].upper()}.zip"
            )

            require(
                record["package"] == expected,
                "Invalid managed filename",
            )

            package = self.package_path(
                directory / expected
            )

            require(
                digest(package) == record["sha256"],
                "Managed package checksum mismatch",
            )

            records.append((package, record))

        return records

    def protected(self):
        protected = set()

        for scope in sorted(SCOPES):
            pointer = self.config / f"latest-{scope}"

            if not pointer.exists():
                require(
                    not pointer.is_symlink(),
                    "Unsafe latest pointer",
                )
                continue

            require(
                regular(pointer),
                "Unsafe latest pointer",
            )

            package = self.package_path(
                pointer.read_text().strip()
            )

            meta = validate_archive(package)

            require(
                meta["scope"] == scope,
                "Latest scope mismatch",
            )

            protected.add(digest(package))

        for filename in ("PINS.json", "DELTA_BASES.json"):
            path = self.config / filename

            if not path.exists():
                require(
                    not path.is_symlink(),
                    "Unsafe protection registry",
                )
                continue

            require(
                regular(path),
                "Unsafe protection registry",
            )

            values = json.loads(
                path.read_text(encoding="utf-8")
            )

            require(
                isinstance(values, list),
                "Invalid protection registry",
            )

            for value in values:
                require(
                    isinstance(value, str)
                    and re.fullmatch(
                        r"[0-9a-f]{64}", value
                    ),
                    "Invalid protected checksum",
                )
                protected.add(value)

        return protected

    def plan(self, scope=None):
        require(
            scope is None or scope in SCOPES,
            "Invalid cleanup scope",
        )

        protected = self.protected()
        records = self.inventory()
        candidates = []

        for package, record in records:
            if scope and record["scope"] != scope:
                continue

            pointer = (
                self.config /
                f"latest-{record['scope']}"
            )

            if not pointer.exists():
                continue

            if record["sha256"] in protected:
                continue

            allowed = {
                package.name,
                "MANAGED.json",
                "SHA256SUMS.txt",
            }

            entries = list(package.parent.iterdir())

            if any(
                entry.name not in allowed
                or not regular(entry)
                for entry in entries
            ):
                continue

            candidates.append({
                "package": str(package),
                "scope": record["scope"],
                "sha256": record["sha256"],
                "bytes": sum(
                    entry.stat().st_size
                    for entry in entries
                ),
            })

        return candidates
