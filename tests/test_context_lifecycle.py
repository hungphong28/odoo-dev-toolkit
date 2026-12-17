import hashlib
import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "lib"),
)

from context_lifecycle import Lifecycle, digest


def make_package(root, project, label, scope="custom"):
    directory = root / "exports" / project / label
    directory.mkdir(parents=True)

    package = directory / (
        f"{project.upper()}_CONTEXT_{scope.upper()}.zip"
    )

    entries = {
        "BASELINE.json": json.dumps({
            "scope": scope,
            "commit": label,
        }).encode(),
        "context/PROJECT_PROFILE.txt": label.encode(),
    }

    manifest = {
        name: hashlib.sha256(data).hexdigest()
        for name, data in entries.items()
    }

    with zipfile.ZipFile(package, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)

        archive.writestr(
            "SHA256.json", json.dumps(manifest)
        )

    return package


def pointer(root, project, package, scope="custom"):
    path = (
        root / "config" / project /
        f"latest-{scope}"
    )
    path.write_text(str(package) + "\n")


def paths(plan):
    return {
        item["package"] for item in plan
    }


with tempfile.TemporaryDirectory(
    prefix="max-lifecycle-qa-"
) as tmp:

    root = Path(tmp)

    for project in ("alpha", "beta"):
        (root / "config" / project).mkdir(
            parents=True
        )
        (root / "exports" / project).mkdir(
            parents=True
        )

    alpha = Lifecycle(root, "alpha")
    beta = Lifecycle(root, "beta")

    old = make_package(root, "alpha", "old")
    new = make_package(root, "alpha", "new")

    alpha.mark(old, "custom")
    alpha.mark(new, "custom")

    assert alpha.plan() == []
    print("NO_LATEST_NO_CLEANUP=PASS")

    pointer(root, "alpha", old)

    assert str(old) not in paths(alpha.plan())
    print("LATEST_PROTECTED=PASS")

    pointer(root, "alpha", new)

    assert paths(alpha.plan()) == {str(old)}
    assert old.exists() and new.exists()
    print("DRY_RUN_NO_DELETE=PASS")

    cfg = root / "config" / "alpha"

    pins = cfg / "PINS.json"
    pins.write_text(json.dumps([digest(old)]))

    assert alpha.plan() == []
    print("PIN_PROTECTION=PASS")

    pins.unlink()

    bases = cfg / "DELTA_BASES.json"
    bases.write_text(json.dumps([digest(old)]))

    assert alpha.plan() == []
    print("DELTA_BASE_PROTECTION=PASS")

    bases.unlink()

    unmanaged = make_package(
        root, "alpha", "legacy"
    )

    assert str(unmanaged) not in paths(alpha.plan())
    print("UNMANAGED_PROTECTION=PASS")

    other = make_package(root, "beta", "other")

    beta.mark(other, "custom")
    pointer(root, "beta", other)

    assert str(other) not in paths(alpha.plan())
    print("PROJECT_ISOLATION=PASS")

    extra = old.parent / "evidence.txt"
    extra.write_text("protected evidence")

    assert alpha.plan() == []
    print("EXTRA_FILE_PROTECTION=PASS")

    extra.unlink()

    symlink = alpha.exports / "external"
    symlink.symlink_to(other.parent)

    assert str(other) not in paths(alpha.plan())
    print("SYMLINK_PROTECTION=PASS")

    assert alpha.plan("core") == []
    print("SCOPE_ISOLATION=PASS")

    checkpoint = root / "checkpoints"
    checkpoint.mkdir()

    evidence = checkpoint / "qa.log"
    evidence.write_text("QA PASS")

    assert str(evidence) not in paths(alpha.plan())
    assert evidence.read_text() == "QA PASS"
    print("CHECKPOINT_PROTECTION=PASS")

    assert paths(alpha.plan()) == {str(old)}

    with old.open("ab") as f:
        f.write(b"tampered")

    try:
        alpha.plan()
    except RuntimeError:
        pass
    else:
        raise AssertionError(
            "Tampered package was accepted"
        )

    print("TAMPER_PROTECTION=PASS")

    assert new.exists()
    assert other.exists()
    assert unmanaged.exists()

print("CONTEXT_RETENTION_PLANNER_QA=PASS")
