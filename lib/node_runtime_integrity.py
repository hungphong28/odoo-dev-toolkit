"""Verify installed Node files against a trusted archive."""

import argparse
import hashlib
import json
import os
import stat
import sys
import tarfile

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from portable_node_install import (
    TOP,
    require,
    safe_member,
    verify_archive,
    secure_directory,
)


def stream_digest(stream):
    h = hashlib.sha256()

    for chunk in iter(
        lambda: stream.read(1048576), b""
    ):
        h.update(chunk)

    return h.hexdigest()


def archive_inventory(artifact, expected):
    verify_archive(artifact, expected)

    result = {}

    with tarfile.open(artifact, "r:xz") as archive:

        for member in archive:
            relative = safe_member(member.name)
            parts = relative.parts[1:]

            if not parts:
                continue

            name = "/".join(parts)

            for i in range(1, len(parts)):
                result.setdefault(
                    "/".join(parts[:i]),
                    ("directory", 0o755),
                )

            if member.isdir():
                result[name] = (
                    "directory", 0o755
                )

            elif member.issym():
                result[name] = (
                    "symlink", member.linkname
                )

            else:
                require(
                    member.isfile(),
                    "UNSUPPORTED_ARCHIVE_ENTRY",
                )

                with archive.extractfile(member) as f:
                    digest = stream_digest(f)

                mode = (
                    0o755 if member.mode & 0o111
                    else 0o644
                )

                result[name] = (
                    "file", mode, digest
                )

    return result


def runtime_inventory(root):
    secure_directory(root)

    require(
        stat.S_IMODE(root.lstat().st_mode) == 0o755,
        "INVALID_RUNTIME_ROOT_MODE",
    )

    result = {}

    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        st = path.lstat()

        require(
            st.st_uid == 0 and st.st_gid == 0,
            "INVALID_RUNTIME_OWNERSHIP",
        )

        if stat.S_ISLNK(st.st_mode):
            result[name] = (
                "symlink", os.readlink(path)
            )

        elif stat.S_ISDIR(st.st_mode):
            result[name] = (
                "directory",
                stat.S_IMODE(st.st_mode),
            )

        elif stat.S_ISREG(st.st_mode):
            require(
                st.st_nlink == 1,
                "RUNTIME_HARDLINK_DENIED",
            )

            fd = os.open(
                path,
                os.O_RDONLY
                | os.O_NOFOLLOW
                | os.O_NONBLOCK,
            )

            with os.fdopen(fd, "rb") as f:
                require(
                    os.fstat(f.fileno()) == st,
                    "RUNTIME_FILE_CHANGED",
                )

                digest = stream_digest(f)

            result[name] = (
                "file",
                stat.S_IMODE(st.st_mode),
                digest,
            )

        else:
            raise ValueError(
                "UNSUPPORTED_RUNTIME_ENTRY"
            )

    return result


def verify_inventory(expected, actual):
    require(
        set(expected) == set(actual),
        "RUNTIME_INVENTORY_MISMATCH",
    )

    for name in sorted(expected):
        require(
            expected[name] == actual[name],
            "RUNTIME_CONTENT_MISMATCH: " + name,
        )


def verify_runtime(root, artifact, expected):
    secure_directory(artifact.parent)

    st = artifact.lstat()

    require(
        stat.S_ISREG(st.st_mode)
        and st.st_uid == 0
        and not st.st_mode & 0o022,
        "UNTRUSTED_RUNTIME_ARTIFACT",
    )

    reference = archive_inventory(
        artifact, expected
    )

    actual = runtime_inventory(root)

    verify_inventory(reference, actual)

    return {
        "status": "NODE_RUNTIME_INTEGRITY_PASS",
        "entries": len(actual),
        "artifact_sha256": expected,
        "runtime_executed": False,
        "runtime_changed": False,
        "execution_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--root", required=True, type=Path
    )

    parser.add_argument(
        "--artifact", required=True, type=Path
    )

    parser.add_argument(
        "--sha256", required=True
    )

    args = parser.parse_args()

    print(json.dumps(
        verify_runtime(
            args.root,
            args.artifact,
            args.sha256,
        ),
        sort_keys=True,
    ))


if __name__ == "__main__":
    main()
