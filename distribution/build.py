"""Build a checksum-addressed toolkit distribution candidate."""

import argparse
import hashlib
import gzip
import io
import json
import os
import stat
import subprocess
import tarfile

from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 64 * 1024 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_files():
    raw = subprocess.check_output(
        [
            "/usr/bin/git", "-C", str(ROOT),
            "ls-files", "-z",
            "--cached", "--others",
            "--exclude-standard",
        ]
    )

    names = sorted(set(
        n.decode("utf-8")
        for n in raw.split(b"\0") if n
    ))

    approved = json.loads(
        (ROOT / "distribution/source-allowlist.json").read_text()
    )

    require(
        isinstance(approved, list)
        and len(approved) == len(set(approved)),
        "INVALID_SOURCE_ALLOWLIST",
    )

    require(
        set(names) == set(approved),
        "SOURCE_ALLOWLIST_MISMATCH",
    )

    result = {}
    total = 0

    for name in names:
        relative = PurePosixPath(name)

        require(
            not relative.is_absolute()
            and ".." not in relative.parts,
            "INVALID_SOURCE_PATH",
        )

        path = ROOT / name

        require(
            path.resolve().is_relative_to(ROOT),
            "SOURCE_PATH_ESCAPE",
        )

        st = path.lstat()

        require(
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1,
            "INVALID_SOURCE_FILE",
        )

        require(
            not any(
                part in {
                    ".git", ".ssh", ".gnupg",
                    "__pycache__", "node_modules",
                }
                for part in relative.parts
            ),
            "PRIVATE_OR_GENERATED_SOURCE",
        )

        require(
            relative.name not in {
                ".env", "runtime.json",
                "credentials.json",
                "approval.sqlite", "journal.sqlite",
            },
            "PRIVATE_SOURCE_FILE",
        )

        total += st.st_size

        require(
            total <= LIMIT,
            "SOURCE_SIZE_LIMIT",
        )

        result[name] = (
            path.read_bytes(),
            0o755 if st.st_mode & 0o111 else 0o644,
        )

    require(
        len(result) <= 10000,
        "SOURCE_FILE_LIMIT",
    )

    require(
        result["VERSION"][0].strip() == b"0.5.0",
        "VERSION_MISMATCH",
    )

    return result


def add_file(archive, name, data, mode=0o644):
    member = tarfile.TarInfo(name)
    member.size = len(data)
    member.mode = mode
    member.uid = member.gid = 0
    member.mtime = 0

    archive.addfile(
        member,
        io.BytesIO(data),
    )


from contextlib import contextmanager


@contextmanager
def reproducible_archive(path):
    with path.open("xb") as raw:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            fileobj=raw,
            mtime=0,
        ) as compressed:
            with tarfile.open(
                fileobj=compressed,
                mode="w",
            ) as archive:
                yield archive


def build(out):
    require(out.is_dir(), "OUTPUT_DIRECTORY_REQUIRED")
    require(not any(out.iterdir()), "OUTPUT_NOT_EMPTY")

    files = source_files()

    manifest = {
        name: digest(data)
        for name, (data, _) in files.items()
    }

    package = out / "toolkit.tar.gz"

    with reproducible_archive(package) as archive:
        for name, (data, mode) in files.items():
            add_file(
                archive,
                "source/" + name,
                data,
                mode,
            )

        add_file(
            archive,
            "source-manifest.json",
            json.dumps(
                manifest,
                sort_keys=True,
            ).encode(),
        )

    package_hash = digest(package.read_bytes())

    (out / "package.sha256").write_text(
        f"{package_hash}  toolkit.tar.gz\n"
    )

    for name in (
        "max_toolkit_install.py",
        "provision_install.py",
        "install.sh",
    ):
        data, mode = files["distribution/" + name]
        target = out / name
        target.write_bytes(data)
        target.chmod(mode)

    (out / "RELEASE_STATUS.txt").write_text(
        "VERSION=0.5.0\n"
        "CHANNEL=FINAL_CANDIDATE\n"
        "FINAL_RELEASE_AUTHORIZED=NO\n"
        "INDEPENDENT_HOST_QA=PENDING\n"
        "FULL_RELEASE_REGRESSION=BLOCKED\n"
        "APT_PACKAGE_CHANGE_QA=PENDING\n"
    )

    outer = out.parent / (
        "MAX_TOOLKIT_V0.5.0_FINAL_CANDIDATE.tar.gz"
    )

    require(not outer.exists(), "ARTIFACT_EXISTS")

    with reproducible_archive(outer) as archive:
        for path in sorted(out.iterdir()):
            add_file(
                archive,
                path.name,
                path.read_bytes(),
                0o755 if path.name == "install.sh"
                else 0o644,
            )

    outer_hash = digest(outer.read_bytes())

    sidecar = outer.with_suffix(
        outer.suffix + ".sha256"
    )

    sidecar.write_text(
        f"{outer_hash}  {outer.name}\n"
    )

    return {
        "status": "DISTRIBUTION_CANDIDATE_BUILT",
        "source_files": len(files),
        "package_sha256": package_hash,
        "artifact": str(outer),
        "artifact_sha256": outer_hash,
        "final_release_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    print(json.dumps(
        build(args.output),
        sort_keys=True,
    ))


if __name__ == "__main__":
    os.umask(0o077)
    main()
