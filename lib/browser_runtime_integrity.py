"""Read-only inventory of immutable browser executable trees."""

import argparse
import hashlib
import json
import os
import stat
import re

from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
ROOT = Path("/opt/max-browser-qa")

MANIFEST = (
    SOURCE / "distribution/manifests/browser-linux-x64.json"
)

MANIFEST_SHA256 = "0404d47fbc5262efea1a62c57fea60bab8ef8ea28885901fab0a7d023639add9"

TREES = ("node_modules", "browsers")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def secure_directory(path):
    for item in (path, *path.parents):
        st = item.lstat()

        require(
            stat.S_ISDIR(st.st_mode)
            and st.st_uid == 0
            and not st.st_mode & 0o022,
            "UNSAFE_BROWSER_DIRECTORY",
        )


def inventory(root):
    secure_directory(root)

    result = {}

    for name in TREES:
        tree = root / name
        secure_directory(tree)

        for path in sorted([tree, *tree.rglob("*")]):
            st = path.lstat()

            require(
                st.st_uid == 0 and st.st_gid == 0,
                "BROWSER_OWNERSHIP_DRIFT",
            )

            relative = path.relative_to(root).as_posix()
            mode = stat.S_IMODE(st.st_mode)

            if stat.S_ISLNK(st.st_mode):
                target = path.resolve(strict=True)

                require(
                    target.is_relative_to(tree),
                    "BROWSER_SYMLINK_ESCAPE",
                )

                result[relative] = [
                    "symlink", os.readlink(path),
                ]

                continue

            require(
                not mode & 0o022,
                "BROWSER_WRITABLE_RUNTIME",
            )

            if stat.S_ISDIR(st.st_mode):
                result[relative] = ["directory", mode]
                continue

            require(
                stat.S_ISREG(st.st_mode)
                and st.st_nlink == 1,
                "UNSAFE_BROWSER_FILE",
            )

            fd = os.open(
                path,
                os.O_RDONLY
                | os.O_NOFOLLOW
                | os.O_NONBLOCK,
            )

            with os.fdopen(fd, "rb") as f:
                actual = os.fstat(f.fileno())

                require(
                    actual == st,
                    "BROWSER_FILE_CHANGED",
                )

                h = hashlib.sha256()

                for chunk in iter(
                    lambda: f.read(1024 * 1024), b""
                ):
                    h.update(chunk)

            result[relative] = [
                "file", mode, st.st_size, h.hexdigest(),
            ]

    return result


def compare(expected, actual):
    require(
        expected.keys() == actual.keys(),
        "BROWSER_INVENTORY_DRIFT",
    )

    require(
        expected == actual,
        "BROWSER_CONTENT_DRIFT",
    )



def portable_entries(entries, root=None):
    """Normalize only validated Playwright installation metadata."""
    prefix = "browsers/.links/"
    metadata = [
        key for key in entries
        if key.startswith(prefix)
    ]

    require(
        len(metadata) == 1,
        "BROWSER_LINK_METADATA_COUNT_INVALID",
    )

    key = metadata[0]
    name = key[len(prefix):]
    value = entries[key]

    require(
        re.fullmatch(r"[0-9a-f]{40}", name),
        "BROWSER_LINK_METADATA_NAME_INVALID",
    )

    require(
        len(value) == 4
        and value[0] == "file"
        and value[1] == 0o644
        and 0 < value[2] <= 4096,
        "BROWSER_LINK_METADATA_FILE_INVALID",
    )

    require(
        entries.get("browsers/.links", [None])[0]
        == "directory",
        "BROWSER_LINK_METADATA_DIRECTORY_INVALID",
    )

    if root is not None:
        path = root / key
        expected = str(
            root / "node_modules/playwright-core"
        ).encode()

        fd = os.open(
            path,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )

        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())

            require(
                stat.S_ISREG(st.st_mode)
                and st.st_uid == 0
                and st.st_gid == 0
                and st.st_nlink == 1
                and stat.S_IMODE(st.st_mode) == 0o644
                and st.st_size == value[2],
                "BROWSER_LINK_METADATA_UNSAFE",
            )

            content = f.read(4097)

        require(
            hashlib.sha256(content).hexdigest()
            == value[3],
            "BROWSER_LINK_METADATA_CHANGED",
        )

        require(
            content in (expected, expected + b"\n"),
            "BROWSER_LINK_METADATA_TARGET_INVALID",
        )

    normalized = dict(entries)
    del normalized[key]
    normalized[prefix + "@installation"] = [
        "validated-installation-metadata", 0o644,
    ]

    return normalized


def verify(root=ROOT, manifest=MANIFEST):
    raw = manifest.read_bytes()

    require(
        hashlib.sha256(raw).hexdigest()
        == MANIFEST_SHA256,
        "BROWSER_MANIFEST_HASH_MISMATCH",
    )

    data = json.loads(raw)

    require(
        data["schema"] == 1
        and data["playwright"] == "1.66.0"
        and data["chromium_revision"] == "1259",
        "BROWSER_MANIFEST_INVALID",
    )

    actual = inventory(root)

    compare(
        portable_entries(data["entries"]),
        portable_entries(actual, root),
    )

    return len(actual)



def prepare_staged_runtime(staging, destination):
    """Verify immutable staged files and normalize installation metadata."""
    staging = Path(staging)
    destination = Path(destination)

    require(
        staging.parent == destination
        and staging.name.startswith(".provision."),
        "INVALID_BROWSER_STAGING_ROOT",
    )

    verify(staging)

    entries = inventory(staging)
    portable_entries(entries, staging)

    keys = [
        key for key in entries
        if key.startswith("browsers/.links/")
    ]

    require(
        len(keys) == 1,
        "BROWSER_LINK_METADATA_COUNT_INVALID",
    )

    path = staging / keys[0]
    target = str(
        destination / "node_modules/playwright-core"
    ).encode()

    name = hashlib.sha1(target).hexdigest()
    new_path = path.parent / name

    if new_path != path:
        require(
            not new_path.exists()
            and not new_path.is_symlink(),
            "BROWSER_LINK_METADATA_COLLISION",
        )

    fd = os.open(
        path,
        os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )

    with os.fdopen(fd, "wb") as f:
        st = os.fstat(f.fileno())

        require(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == 0
            and st.st_gid == 0
            and st.st_nlink == 1
            and stat.S_IMODE(st.st_mode) == 0o644,
            "BROWSER_LINK_METADATA_UNSAFE",
        )

        f.seek(0)
        f.write(target)
        f.truncate()
        f.flush()
        os.fsync(f.fileno())

    if new_path != path:
        path.rename(new_path)

    actual = inventory(staging)
    raw = MANIFEST.read_bytes()

    require(
        hashlib.sha256(raw).hexdigest()
        == MANIFEST_SHA256,
        "BROWSER_MANIFEST_HASH_MISMATCH",
    )

    expected = json.loads(raw)["entries"]

    compare(
        portable_entries(expected),
        portable_entries(actual),
    )

    return len(actual)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--inventory", action="store_true"
    )

    parser.add_argument(
        "--prepare-staging",
        type=Path,
    )

    args = parser.parse_args()

    if args.prepare_staging is not None:
        count = prepare_staged_runtime(
            args.prepare_staging, ROOT
        )

        print(json.dumps({
            "status": "BROWSER_STAGING_PASS",
            "entries": count,
            "execution_authorized": False,
        }, sort_keys=True))

        return


    if args.inventory:
        print(json.dumps({
            "schema": 1,
            "playwright": "1.66.0",
            "chromium_revision": "1259",
            "entries": inventory(ROOT),
        }, sort_keys=True))
    else:
        print(json.dumps({
            "status": "BROWSER_INTEGRITY_PASS",
            "entries": verify(),
            "runtime_executed": False,
            "execution_authorized": False,
        }, sort_keys=True))


if __name__ == "__main__":
    main()
