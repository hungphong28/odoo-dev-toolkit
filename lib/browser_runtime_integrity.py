"""Read-only inventory of immutable browser executable trees."""

import argparse
import hashlib
import json
import os
import stat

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

    compare(data["entries"], actual)

    return len(actual)


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--inventory", action="store_true"
    )

    args = parser.parse_args()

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
