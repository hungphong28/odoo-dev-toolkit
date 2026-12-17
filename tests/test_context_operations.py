import json
import multiprocessing
import sys
import tempfile
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "lib"),
)

from context_operations import (
    Operations,
    project_lock,
)

from test_context_lifecycle import (
    make_package,
    pointer,
)


def lock_probe(config, queue):
    try:
        with project_lock(
            config, blocking=False
        ):
            queue.put("ACQUIRED")
    except BlockingIOError:
        queue.put("BLOCKED")


with tempfile.TemporaryDirectory(
    prefix="max-operations-qa-"
) as temporary:

    root = Path(temporary)

    for project in ("alpha", "beta"):
        (
            root / "config" / project
        ).mkdir(parents=True)

        (
            root / "exports" / project
        ).mkdir(parents=True)

    alpha = Operations(root, "alpha")
    beta = Operations(root, "beta")

    old = make_package(
        root, "alpha", "old"
    )
    new = make_package(
        root, "alpha", "new"
    )
    pinned = make_package(
        root, "alpha", "pinned"
    )
    base = make_package(
        root, "alpha", "delta-base"
    )
    legacy = make_package(
        root, "alpha", "legacy"
    )
    core = make_package(
        root, "alpha", "core", "core"
    )
    other = make_package(
        root, "beta", "other"
    )

    for package in (
        old, new, pinned, base
    ):
        alpha.mark(package, "custom")

    alpha.mark(core, "core")
    beta.mark(other, "custom")

    pointer(root, "alpha", new)
    pointer(root, "alpha", core, "core")
    pointer(root, "beta", other)

    alpha.pin(pinned)
    alpha.protect_delta_base(base)

    evidence = root / "checkpoints"
    evidence.mkdir()

    qa = evidence / "qa.log"
    qa.write_text("QA PASS")

    queue = multiprocessing.Queue()

    with project_lock(alpha.config):
        process = multiprocessing.Process(
            target=lock_probe,
            args=(alpha.config, queue),
        )
        process.start()

        assert queue.get(timeout=10) == "BLOCKED"

        process.join(timeout=10)
        assert process.exitcode == 0

        with project_lock(
            beta.config, blocking=False
        ):
            pass

    print("PROJECT_LOCK=PASS")
    print("MULTIPROJECT_LOCK_ISOLATION=PASS")

    preview = alpha.cleanup(
        "custom", dry_run=True
    )

    assert preview["deleted"] == []
    assert len(preview["candidates"]) == 1
    assert old.exists()

    print("CLEANUP_DRY_RUN=PASS")

    result = alpha.cleanup(
        "custom", dry_run=False
    )

    assert result["deleted"] == [str(old)]
    assert result["reclaimed_bytes"] > 0
    assert not old.exists()
    assert not old.parent.exists()

    for package in (
        new, pinned, base,
        legacy, core, other,
    ):
        assert package.exists()

    assert qa.read_text() == "QA PASS"

    print("SCOPED_DELETE=PASS")
    print("LATEST_RETAINED=PASS")
    print("PIN_RETAINED=PASS")
    print("DELTA_BASE_RETAINED=PASS")
    print("LEGACY_RETAINED=PASS")
    print("OTHER_SCOPE_RETAINED=PASS")
    print("OTHER_PROJECT_RETAINED=PASS")
    print("QA_EVIDENCE_RETAINED=PASS")

    alpha.pin(pinned, enabled=False)

    result = alpha.cleanup(
        "custom", dry_run=False
    )

    assert result["deleted"] == [
        str(pinned)
    ]

    assert base.exists()

    print("UNPIN_CLEANUP=PASS")

    result = alpha.cleanup(
        "custom", dry_run=False
    )

    assert result["deleted"] == []

    print("CLEANUP_IDEMPOTENCY=PASS")

print("CONTEXT_OPERATIONS_QA=PASS")
