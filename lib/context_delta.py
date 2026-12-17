"""Managed delta creation with conservative base retention."""

import json
import os
import subprocess
import tempfile

from pathlib import Path

from context_lifecycle import (
    digest,
    require,
    safe_directory,
    validate_archive,
)

from context_operations import (
    Operations,
    atomic_json,
    project_lock,
)


def create_delta(root, project, engine, previous, current):
    ops = Operations(Path(root), project)

    with project_lock(ops.config):

        previous = ops.package_path(previous)
        current = ops.package_path(current)

        old_meta = validate_archive(previous)
        new_meta = validate_archive(current)

        require(
            old_meta["scope"] == new_meta["scope"],
            "Delta scope mismatch",
        )

        base_sha = digest(previous)
        target_sha = digest(current)

        require(
            base_sha != target_sha,
            "Identical packages",
        )

        ops.protected()

        registry = ops.config / "DELTA_BASES.json"

        values = (
            set(json.loads(registry.read_text()))
            if registry.exists()
            else set()
        )

        # Protect the base before creating the delta.
        values.add(base_sha)

        atomic_json(registry, sorted(values))

        parent = ops.root / "deltas"
        parent.mkdir(mode=0o700, exist_ok=True)
        safe_directory(parent)

        project_dir = parent / project
        project_dir.mkdir(mode=0o700, exist_ok=True)
        safe_directory(project_dir)

        directory = Path(tempfile.mkdtemp(
            prefix="delta-",
            dir=project_dir,
        ))

        output = directory / (
            f"{project.upper()}_CONTEXT_DELTA.zip"
        )

        restored = directory / ".restore-test.zip"

        metadata = directory / "DEPENDENCY.json"

        try:
            subprocess.run([
                str(engine),
                "delta",
                str(current),
                "--previous",
                str(previous),
                "--output",
                str(output),
            ], check=True)

            subprocess.run([
                str(engine),
                "validate",
                str(output),
            ], check=True)

            # Prove that the delta is actually usable.
            subprocess.run([
                str(engine),
                "apply",
                str(output),
                "--previous",
                str(previous),
                "--output",
                str(restored),
            ], check=True)

            validate_archive(restored)

            import zipfile

            with zipfile.ZipFile(restored) as a:
                with zipfile.ZipFile(current) as b:
                    require(
                        set(a.namelist())
                        == set(b.namelist()),
                        "Restored entries mismatch",
                    )

                    for name in a.namelist():
                        require(
                            a.read(name) == b.read(name),
                            "Restored content mismatch",
                        )

            restored.unlink()

            atomic_json(metadata, {
                "schema": 1,
                "project": project,
                "scope": new_meta["scope"],
                "base": str(previous),
                "base_sha256": base_sha,
                "target_sha256": target_sha,
                "delta_sha256": digest(output),
            })

        except Exception:
            for path in (
                output, restored, metadata
            ):
                if (
                    path.is_file()
                    and not path.is_symlink()
                ):
                    path.unlink()

            directory.rmdir()

            # Keep base protection on failure.
            raise

        print(f"DELTA={output}")
        print(f"BASE_SHA256={base_sha}")
        print(f"TARGET_SHA256={target_sha}")
        print("DELTA_RESTORE_VERIFIED=PASS")
        print("MANAGED_DELTA=PASS")


if __name__ == "__main__":
    import sys

    root, project, engine, previous, current = (
        sys.argv[1:]
    )

    create_delta(
        root,
        project,
        engine,
        previous,
        current,
    )
