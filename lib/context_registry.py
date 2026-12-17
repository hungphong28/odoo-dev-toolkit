"""Explicit project registration and bounded discovery."""

import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from context_lifecycle import require, safe_directory
from context_operations import project_lock


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def repository(path):
    path = safe_directory(Path(path))

    require(
        git(path, "rev-parse", "--show-toplevel")
        == str(path),
        "Path is not repository root",
    )

    git(path, "rev-parse", "HEAD")

    return path


def discover(root):
    root = safe_directory(Path(root))

    results = set()

    for directory in sorted(root.iterdir()):

        if directory.is_symlink():
            continue

        if not directory.is_dir():
            continue

        if not directory.name.endswith(
            ("-dev", "-staging")
        ):
            continue

        candidates = [
            directory,
            directory / "source",
            directory / "src",
        ]

        for name in ("source", "src"):
            parent = directory / name

            if parent.is_dir() and not parent.is_symlink():
                candidates.extend(
                    child
                    for child in parent.iterdir()
                    if child.is_dir()
                    and not child.is_symlink()
                )

        for candidate in candidates:
            if not candidate.is_dir():
                continue

            try:
                repo = repository(candidate)
            except (
                RuntimeError,
                subprocess.CalledProcessError,
            ):
                continue

            results.add(str(repo))

    return sorted(results)


def validate_groups(path):
    rules = json.loads(
        Path(path).read_text(encoding="utf-8")
    )

    require(
        isinstance(rules, dict),
        "Invalid group rules",
    )

    require(
        set(rules) <= {
            "custom",
            "third_party",
            "platform",
        },
        "Unknown source group",
    )

    prefixes = {}

    for group, values in rules.items():
        require(
            isinstance(values, list),
            "Invalid group prefix list",
        )

        for value in values:
            require(
                isinstance(value, str)
                and bool(value.strip())
                and not Path(value).is_absolute()
                and ".." not in Path(value).parts,
                "Invalid group prefix",
            )

            prefix = value.rstrip("/")

            require(
                prefix not in ("", "."),
                "Overbroad group prefix",
            )

            require(
                prefix not in prefixes
                or prefixes[prefix] == group,
                "Conflicting group prefix",
            )

            prefixes[prefix] = group

    return json.dumps(
        rules, sort_keys=True, indent=2
    ) + "\n"


def register(root, project, repo, context, groups):
    require(
        re.fullmatch(
            r"[a-z0-9][a-z0-9_-]*", project
        ),
        "Invalid project name",
    )

    root = safe_directory(Path(root))
    repo = repository(repo)
    context = safe_directory(Path(context))

    require(
        not root.is_relative_to(repo)
        and not context.is_relative_to(repo),
        "Context must be outside repository",
    )

    config_root = root / "config"

    config_root.mkdir(
        mode=0o700, exist_ok=True
    )

    safe_directory(config_root)

    expected = {
        "repo": str(repo) + "\n",
        "context": str(context) + "\n",
        "groups.json": validate_groups(groups),
    }

    config = config_root / project

    with project_lock(config_root):

        for existing in config_root.iterdir():

            if existing == config:
                continue

            if existing.is_symlink():
                continue

            if not existing.is_dir():
                continue

            for key, value in (
                ("repo", repo),
                ("context", context),
            ):
                path = existing / key

                if path.is_symlink():
                    raise RuntimeError(
                        "Unsafe existing registry"
                    )

                if path.is_file():
                    require(
                        Path(
                            path.read_text().strip()
                        ).resolve() != value,
                        f"{key} already registered",
                    )

        if config.exists() or config.is_symlink():
            safe_directory(config)

            for name, value in expected.items():
                path = config / name

                require(
                    path.is_file()
                    and not path.is_symlink(),
                    "Existing configuration incomplete",
                )

                actual = path.read_text()

                if name == "groups.json":
                    actual = validate_groups(path)

                require(
                    actual == value,
                    "Existing configuration differs",
                )

            return "EXISTING_REUSED"

        temporary = Path(tempfile.mkdtemp(
            prefix=".register-",
            dir=config_root,
        ))

        try:
            for name, value in expected.items():
                path = temporary / name

                with path.open(
                    "x", encoding="utf-8"
                ) as stream:
                    stream.write(value)

                path.chmod(0o600)

            os.rename(temporary, config)

        finally:
            if temporary.exists():
                for name in expected:
                    path = temporary / name

                    if path.is_file():
                        path.unlink()

                temporary.rmdir()

    return "CREATED"


def main():
    parser = argparse.ArgumentParser()

    commands = parser.add_subparsers(
        dest="action", required=True
    )

    discovery = commands.add_parser("discover")

    discovery.add_argument(
        "--root", default="/opt"
    )

    registration = commands.add_parser("register")

    registration.add_argument("project")
    registration.add_argument("--repo", required=True)
    registration.add_argument("--context", required=True)
    registration.add_argument("--groups", required=True)

    registration.add_argument(
        "--root",
        default=os.environ.get(
            "MAX_PROJECT_CONTEXT_ROOT",
            "/opt/max-project-context",
        ),
    )

    args = parser.parse_args()

    if args.action == "discover":
        for path in discover(args.root):
            print(path)

        return

    result = register(
        args.root,
        args.project,
        args.repo,
        args.context,
        args.groups,
    )

    print(f"PROJECT={args.project}")
    print(f"REGISTRATION={result}")
    print("PROJECT_REGISTRATION=PASS")


if __name__ == "__main__":
    main()
