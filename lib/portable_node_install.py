"""Validate a checksum-pinned portable Node distribution."""

import sys
import argparse
import hashlib
import json
import os
import re
import stat
import tarfile
import shutil
import subprocess
import tempfile
import fcntl

from pathlib import Path, PurePosixPath

VERSION = "24.24.0"
NPM_VERSION = "11.21.3"

TOP = f"node-v{VERSION}-linux-x64"

LIMIT = 128 * 1024 * 1024
EXPANDED_LIMIT = 512 * 1024 * 1024

HEX = re.compile(r"[0-9a-f]{64}\Z")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def safe_member(name):
    p = PurePosixPath(name)

    require(
        bool(p.parts)
        and not p.is_absolute()
        and ".." not in p.parts
        and p.parts[0] == TOP
        and p.as_posix() == name,
        "UNSAFE_NODE_ARCHIVE_PATH",
    )

    return p


def safe_link(member):
    target = PurePosixPath(member.linkname)

    require(
        not target.is_absolute(),
        "UNSAFE_NODE_LINK",
    )

    parts = list(
        PurePosixPath(member.name).parent.parts
    )

    for part in target.parts:
        if part == "..":
            require(
                len(parts) > 1,
                "NODE_LINK_ESCAPE",
            )
            parts.pop()
        elif part != ".":
            parts.append(part)

    require(
        parts and parts[0] == TOP,
        "NODE_LINK_ESCAPE",
    )

    return "/".join(parts)


def verify_archive(path, expected):
    require(
        isinstance(expected, str)
        and HEX.fullmatch(expected),
        "INVALID_NODE_SHA256",
    )

    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )

    with os.fdopen(fd, "rb") as f:
        s = os.fstat(f.fileno())

        require(
            stat.S_ISREG(s.st_mode)
            and 0 < s.st_size <= LIMIT,
            "INVALID_NODE_ARTIFACT",
        )

        digest = hashlib.sha256()

        for chunk in iter(
            lambda: f.read(1024 * 1024), b""
        ):
            digest.update(chunk)

        require(
            digest.hexdigest() == expected,
            "NODE_ARTIFACT_HASH_MISMATCH",
        )

        f.seek(0)

        entries = {}
        links = {}
        total = 0

        with tarfile.open(
            fileobj=f, mode="r:xz"
        ) as archive:

            for member in archive:
                safe_member(member.name)

                require(
                    member.name not in entries
                    and len(entries) < 30000,
                    "NODE_ARCHIVE_INVENTORY_INVALID",
                )

                require(
                    member.isfile()
                    or member.isdir()
                    or member.issym(),
                    "UNSAFE_NODE_ARCHIVE_TYPE",
                )

                if member.issym():
                    links[member.name] = safe_link(
                        member
                    )

                if member.isfile():
                    total += member.size

                require(
                    total <= EXPANDED_LIMIT,
                    "NODE_ARCHIVE_TOO_LARGE",
                )

                entries[member.name] = member.type

        require(
            entries.get(f"{TOP}/bin/node")
            in (tarfile.REGTYPE, tarfile.AREGTYPE),
            "NODE_BINARY_MISSING",
        )

        require(
            f"{TOP}/bin/npm" in entries,
            "NPM_ENTRYPOINT_MISSING",
        )

        for name, target in links.items():
            require(
                target in entries,
                "NODE_LINK_TARGET_MISSING",
            )

        for name in entries:
            for parent in PurePosixPath(name).parents:
                require(
                    parent.as_posix() not in links,
                    "NODE_LINK_PARENT_DENIED",
                )

    return {
        "status": "NODE_ARTIFACT_VERIFIED",
        "version": VERSION,
        "npm_version_expected": NPM_VERSION,
        "sha256": expected,
        "entries": len(entries),
        "expanded_bytes": total,
        "runtime_installed": False,
        "execution_authorized": False,
    }



def secure_directory(path):
    for item in (path, *path.parents):
        st = item.lstat()
        require(
            stat.S_ISDIR(st.st_mode)
            and st.st_uid == 0
            and not st.st_mode & 0o022,
            "UNSAFE_NODE_DIRECTORY",
        )


def check_runtime(root):
    secure_directory(root)

    for item in root.rglob("*"):
        st = item.lstat()

        require(
            st.st_uid == 0,
            "UNSAFE_NODE_OWNER",
        )

        if item.is_symlink():
            require(
                item.resolve(strict=True).is_relative_to(root),
                "UNSAFE_NODE_RUNTIME_LINK",
            )
        else:
            require(
                not st.st_mode & 0o022,
                "UNSAFE_NODE_RUNTIME_MODE",
            )

    env = {
        "PATH": str(root / "bin") + ":/usr/bin:/bin",
        "LC_ALL": "C",
    }

    for name, expected in (
        ("node", "v" + VERSION),
        ("npm", NPM_VERSION),
    ):
        result = subprocess.run(
            [str(root / "bin" / name), "--version"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )

        require(
            result.stdout.strip() == expected,
            "NODE_RUNTIME_VERSION_MISMATCH",
        )


def install_runtime(artifact, expected, parent):
    sys.path.insert(
        0, str(Path(__file__).resolve().parent)
    )
    require(os.geteuid() == 0, "ROOT_REQUIRED")

    parent = Path(parent)

    require(
        parent == Path("/opt/max-ai-runtime-v050")
        or (
            parent.parent == Path("/opt")
            and parent.name.startswith(
                "max-node-install-qa."
            )
        ),
        "INVALID_NODE_INSTALL_PREFIX",
    )

    if parent == Path("/opt/max-ai-runtime-v050"):
        secure_directory(parent.parent)

        if not parent.exists() and not parent.is_symlink():
            parent.mkdir(mode=0o711)

        secure_directory(parent)
        parent.chmod(0o711)

    secure_directory(parent)

    target = parent / "node"

    fd = os.open(
        parent / ".node-install.lock",
        os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
        0o600,
    )

    with os.fdopen(fd, "w") as lock:
        fcntl.flock(
            lock,
            fcntl.LOCK_EX | fcntl.LOCK_NB,
        )

        if target.exists() or target.is_symlink():
            from node_runtime_integrity import verify_runtime

            verify_runtime(target, artifact, expected)
            check_runtime(target)

            return {
                "status": "NODE_RUNTIME_REUSED",
                "runtime_installed": True,
                "runtime_changed": False,
                "execution_authorized": False,
            }

        with tempfile.TemporaryDirectory(
            prefix=".node-stage-",
            dir=parent,
        ) as directory:

            stage = Path(directory)
            archive = stage / "node.tar.xz"

            reader = os.open(
                artifact,
                os.O_RDONLY
                | os.O_NOFOLLOW
                | os.O_NONBLOCK,
            )

            with os.fdopen(reader, "rb") as src:
                st = os.fstat(src.fileno())

                require(
                    stat.S_ISREG(st.st_mode)
                    and 0 < st.st_size <= LIMIT,
                    "INVALID_NODE_ARTIFACT",
                )

                with archive.open("xb") as dst:
                    total = 0

                    for chunk in iter(
                        lambda: src.read(1048576), b""
                    ):
                        total += len(chunk)

                        require(
                            total <= LIMIT,
                            "NODE_ARTIFACT_TOO_LARGE",
                        )

                        dst.write(chunk)

            verify_archive(archive, expected)

            links = []

            with tarfile.open(
                archive, mode="r:xz"
            ) as tar:

                for member in tar:
                    relative = safe_member(member.name)
                    dest = stage / relative

                    if member.issym():
                        safe_link(member)
                        links.append((dest, member.linkname))
                        continue

                    if member.isdir():
                        dest.mkdir(
                            parents=True,
                            exist_ok=True,
                        )
                        dest.chmod(0o755)
                        continue

                    require(
                        member.isfile(),
                        "UNSAFE_NODE_ARCHIVE_TYPE",
                    )

                    dest.parent.mkdir(
                        parents=True,
                        exist_ok=True,
                    )

                    with tar.extractfile(member) as src:
                        with dest.open("xb") as dst:
                            shutil.copyfileobj(src, dst)

                    dest.chmod(
                        0o755 if member.mode & 0o111
                        else 0o644
                    )

            for dest, link in links:
                dest.parent.mkdir(
                    parents=True,
                    exist_ok=True,
                )
                dest.symlink_to(link)

            root = stage / TOP

            for item in root.rglob("*"):
                if not item.is_symlink() and item.is_dir():
                    item.chmod(0o755)

            root.chmod(0o755)

            check_runtime(root)

            require(
                not target.exists()
                and not target.is_symlink(),
                "NODE_TARGET_ALREADY_EXISTS",
            )

            os.rename(root, target)

        check_runtime(target)

    return {
        "status": "NODE_RUNTIME_INSTALLED",
        "runtime_installed": True,
        "runtime_changed": True,
        "version": VERSION,
        "npm_version": NPM_VERSION,
        "sha256": expected,
        "execution_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--artifact", required=True, type=Path
    )

    parser.add_argument("--sha256", required=True)

    parser.add_argument(
        "--install-parent", type=Path
    )

    args = parser.parse_args()

    if args.install_parent:
        result = install_runtime(
            args.artifact,
            args.sha256,
            args.install_parent,
        )
    else:
        result = verify_archive(
            args.artifact, args.sha256
        )

    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
