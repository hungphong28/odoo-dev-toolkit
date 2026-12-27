import pathlib
import subprocess
import tempfile
import unittest

from unittest.mock import patch

from source_graph import refresh
from context_snapshot import retrieve


class ContextSnapshotTest(unittest.TestCase):

    def setUp(self):

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        base = pathlib.Path(temp.name)

        self.root = base / "source"
        self.root.mkdir()

        addon = self.root / "fixture"
        addon.mkdir()

        (addon / "__manifest__.py").write_text(
            repr({"name": "Fixture", "depends": []})
        )

        self.source = addon / "models.py"

        self.source.write_text(
            "class FixtureModel:\n"
            "    _name = 'fixture.model'\n\n"
            "    def target_method(self):\n"
            "        return 42\n"
        )

        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git(
            "config", "user.email",
            "fixture@example.invalid"
        )

        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")

        self.commit = self.git(
            "rev-parse", "HEAD"
        ).strip()

        self.db = base / "graph.sqlite"

        refresh(self.root, self.db)

    def git(self, *args):

        return subprocess.check_output([
            "git", "-C", str(self.root), *args
        ]).decode()

    def run_context(self, queries=None):

        return retrieve(
            self.root,
            self.db,
            self.commit,
            queries or ["target_method"],
        )

    def test_verified_snapshot(self):

        result = self.run_context()

        self.assertTrue(result["snapshot_verified"])

        self.assertEqual(
            result["commit"], self.commit
        )

        self.assertEqual(
            len(result["graph_sha256"]), 64
        )

        self.assertEqual(
            len(result["context_sha256"]), 64
        )

    def test_deterministic_context_hash(self):

        a = self.run_context()
        b = self.run_context()

        self.assertEqual(
            a["context_sha256"],
            b["context_sha256"],
        )

    def test_wrong_commit(self):

        self.commit = "0" * 40

        with self.assertRaisesRegex(
            ValueError, "COMMIT_MISMATCH"
        ):
            self.run_context()

    def test_dirty_source(self):

        self.source.write_text("changed = True\n")

        with self.assertRaisesRegex(
            ValueError, "DIRTY_WORKTREE"
        ):
            self.run_context()

    def test_untracked_file(self):

        (self.root / "extra.py").write_text("x=1")

        with self.assertRaisesRegex(
            ValueError, "DIRTY_WORKTREE"
        ):
            self.run_context()

    def test_active_graph_sidecar(self):

        pathlib.Path(
            str(self.db) + "-wal"
        ).touch()

        with self.assertRaisesRegex(
            ValueError, "ACTIVE_GRAPH_SIDECAR"
        ):
            self.run_context()

    def test_missing_context(self):

        with self.assertRaisesRegex(
            ValueError, "INCOMPLETE_CONTEXT"
        ):
            self.run_context(["missing_method"])

    def test_graph_drift(self):

        from unified_task_context import retrieve as real

        def changed(*args, **kwargs):

            result = real(*args, **kwargs)

            with self.db.open("ab") as stream:
                stream.write(b"changed")

            return result

        with patch(
            "context_snapshot.unified",
            side_effect=changed,
        ):

            with self.assertRaisesRegex(
                ValueError, "GRAPH_DRIFT"
            ):
                self.run_context()

    def test_source_drift(self):

        from unified_task_context import retrieve as real

        def changed(*args, **kwargs):

            result = real(*args, **kwargs)

            self.source.write_text("changed = True\n")

            return result

        with patch(
            "context_snapshot.unified",
            side_effect=changed,
        ):

            with self.assertRaisesRegex(
                ValueError, "STALE_INDEX|SOURCE_DRIFT"
            ):
                self.run_context()

    def test_no_transfer_authority(self):

        result = self.run_context()

        self.assertFalse(
            result["external_transfer_authorized"]
        )

        self.assertFalse(
            result["semantic_completeness_verified"]
        )

    def test_ignored_indexed_source(self):

        ignore = self.root / ".gitignore"

        ignore.write_text("ignored.py\n")

        self.git("add", ".gitignore")
        self.git("commit", "-qm", "Ignore fixture")

        self.commit = self.git(
            "rev-parse", "HEAD"
        ).strip()

        ignored = self.source.parent / "ignored.py"

        ignored.write_text(
            "class IgnoredModel:\n"
            "    _name = 'ignored.model'\n"
        )

        refresh(self.root, self.db)

        with self.assertRaisesRegex(
            ValueError, "INDEX_OUTSIDE_TRACKED_SOURCE"
        ):
            self.run_context()


if __name__ == "__main__":
    unittest.main()
