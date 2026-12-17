import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "lib"),
)

from context_registry import discover, register


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
        stderr=subprocess.DEVNULL,
    ).strip()


def create_repo(path):
    path.mkdir(parents=True)

    git(path, "init", "-b", "main")
    git(path, "config", "user.name", "Toolkit QA")
    git(path, "config", "user.email", "qa@example.invalid")

    (path / "source.txt").write_text("QA source")

    git(path, "add", "source.txt")
    git(path, "commit", "-m", "Initial")

    return path


def blocked(action):
    try:
        action()
    except RuntimeError:
        return

    raise AssertionError("Unsafe operation accepted")


with tempfile.TemporaryDirectory(
    prefix="max-registry-qa-"
) as tmp:

    root = Path(tmp)

    alpha = create_repo(
        root / "alpha-dev" / "source" / "alpha"
    )

    beta = create_repo(
        root / "beta-dev" / "source"
    )

    ignored = create_repo(
        root / "gamma-prod" / "source"
    )

    baseline = {
        repo: git(repo, "rev-parse", "HEAD")
        for repo in (alpha, beta, ignored)
    }

    assert set(discover(root)) == {
        str(alpha), str(beta)
    }

    print("NESTED_DISCOVERY=PASS")
    print("PROD_DISCOVERY_EXCLUSION=PASS")

    context_root = root / "context"

    context_root.mkdir()

    alpha_ctx = context_root / "alpha"
    beta_ctx = context_root / "beta"

    alpha_ctx.mkdir()
    beta_ctx.mkdir()

    profile = alpha_ctx / "PROJECT_PROFILE.txt"
    profile.write_text("Existing verified context")

    groups = root / "groups.json"

    groups.write_text(json.dumps({
        "custom": ["source.txt"]
    }))

    assert register(
        context_root,
        "alpha",
        alpha,
        alpha_ctx,
        groups,
    ) == "CREATED"

    assert register(
        context_root,
        "beta",
        beta,
        beta_ctx,
        groups,
    ) == "CREATED"

    print("MULTIPROJECT_REGISTRATION=PASS")

    config = context_root / "config" / "alpha"

    before = {
        path.name: path.read_bytes()
        for path in config.iterdir()
    }

    assert register(
        context_root,
        "alpha",
        alpha,
        alpha_ctx,
        groups,
    ) == "EXISTING_REUSED"

    assert before == {
        path.name: path.read_bytes()
        for path in config.iterdir()
    }

    print("IDEMPOTENT_REGISTRATION=PASS")

    blocked(lambda: register(
        context_root,
        "alpha",
        beta,
        alpha_ctx,
        groups,
    ))

    print("CONFIG_OVERWRITE_BLOCKED=PASS")

    blocked(lambda: register(
        context_root,
        "duplicate",
        alpha,
        beta_ctx,
        groups,
    ))

    print("DUPLICATE_REPOSITORY_BLOCKED=PASS")

    blocked(lambda: register(
        context_root,
        "unsafe",
        alpha,
        alpha,
        groups,
    ))

    print("CONTEXT_INSIDE_REPO_BLOCKED=PASS")

    groups.write_text(json.dumps({
        "custom": ["../unsafe"]
    }))

    blocked(lambda: register(
        context_root,
        "alpha",
        alpha,
        alpha_ctx,
        groups,
    ))

    print("INVALID_GROUP_RULE_BLOCKED=PASS")

    assert profile.read_text() == (
        "Existing verified context"
    )

    print("EXISTING_CONTEXT_PRESERVED=PASS")

    for repo, commit in baseline.items():
        assert git(repo, "rev-parse", "HEAD") == commit
        assert git(repo, "status", "--porcelain") == ""

    print("REPOSITORIES_UNCHANGED=PASS")

print("CONTEXT_REGISTRY_QA=PASS")
