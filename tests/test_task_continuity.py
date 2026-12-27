import os
import tempfile
import unittest
from pathlib import Path

from task_continuity import (
    TaskStore,
    workspace_writer_lock,
    hash_value,
)


class TaskContinuityTest(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.root = Path(temp.name)
        self.store = TaskStore(
            self.root / "state"
        )

        self.base = hash_value("baseline")
        self.scope = hash_value("scope")
        self.inputs = hash_value("inputs")

        self.store.initialize(
            "max",
            "task-001",
            self.base,
            self.scope,
            "codex",
        )

        self.evidence = self.root / "qa.log"
        self.evidence.write_text("QA=PASS\n")

    def record(self, gate="safety"):
        return self.store.record_gate(
            gate,
            "PASS",
            0,
            self.evidence,
            self.inputs,
        )

    def test_persistent_state(self):
        other = TaskStore(
            self.root / "state"
        )
        self.assertEqual(
            other.read()["task"],
            "task-001",
        )

    def test_duplicate_init(self):
        with self.assertRaises(FileExistsError):
            self.store.initialize(
                "max",
                "other",
                self.base,
                self.scope,
            )

    def test_private_permissions(self):
        path = self.store.state_path
        self.assertEqual(
            path.stat().st_mode & 0o777,
            0o600,
        )

    def test_valid_evidence_reuse(self):
        self.record()
        self.assertTrue(
            self.store.reusable(
                "safety",
                self.inputs,
            )
        )

    def test_changed_evidence(self):
        self.record()
        self.evidence.write_text("changed")
        self.assertFalse(
            self.store.reusable(
                "safety",
                self.inputs,
            )
        )

    def test_deleted_evidence(self):
        self.record()
        self.evidence.unlink()
        self.assertFalse(
            self.store.reusable(
                "safety",
                self.inputs,
            )
        )

    def test_changed_inputs(self):
        self.record()
        self.assertFalse(
            self.store.reusable(
                "safety",
                hash_value("new inputs"),
            )
        )

    def test_false_pass_rejected(self):
        with self.assertRaises(ValueError):
            self.store.record_gate(
                "safety",
                "PASS",
                1,
                self.evidence,
                self.inputs,
            )

    def test_gate_order(self):
        with self.assertRaises(RuntimeError):
            self.record("qa")

    def test_downstream_invalidation(self):
        self.record("safety")
        self.record("source")
        self.record("qa")

        self.record("source")

        self.assertFalse(
            self.store.reusable(
                "qa",
                self.inputs,
            )
        )

    def test_failed_gate_not_reusable(self):
        self.store.record_gate(
            "safety",
            "FAIL",
            1,
            self.evidence,
            self.inputs,
        )

        self.assertFalse(
            self.store.reusable(
                "safety",
                self.inputs,
            )
        )

    def test_repeat_failure_blocked(self):
        problem = hash_value("problem")
        approach = hash_value("approach")

        self.store.attempt(
            problem,
            approach,
            "FAIL",
        )

        result = self.store.attempt(
            problem,
            approach,
            "FAIL",
        )

        self.assertEqual(
            result["decision"],
            "BLOCK_REPEAT",
        )

    def test_three_failure_limit(self):
        problem = hash_value("problem")

        for i in range(3):
            result = self.store.attempt(
                problem,
                hash_value(i),
                "FAIL",
            )

        self.assertEqual(
            result["decision"],
            "REVIEW_REQUIRED",
        )

        result = self.store.attempt(
            problem,
            hash_value(4),
            "FAIL",
        )

        self.assertEqual(
            result["decision"],
            "REVIEW_REQUIRED",
        )

        self.assertEqual(
            len(self.store.read()["attempts"]),
            3,
        )

    def test_success_resets_failure_sequence(self):
        problem = hash_value("problem")

        self.store.attempt(
            problem,
            hash_value("first"),
            "FAIL",
        )

        self.store.attempt(
            problem,
            hash_value("fix"),
            "PASS",
        )

        result = self.store.attempt(
            problem,
            hash_value("first"),
            "FAIL",
        )

        self.assertEqual(
            result["decision"],
            "RECORDED",
        )

    def test_resume_next_gate(self):
        self.record("safety")
        result = self.store.resume()

        self.assertEqual(
            result["verified_gates"],
            ["safety"],
        )

        self.assertEqual(
            result["next_gate"],
            "source",
        )

    def test_resume_invalidated_evidence(self):
        self.record("safety")
        self.evidence.write_text("changed")

        self.assertEqual(
            self.store.resume()["next_gate"],
            "safety",
        )

    def test_provider_handoff(self):
        self.record()

        result = self.store.handoff(
            "claude",
            "confirmed_quota",
        )

        self.assertEqual(
            result["provider"],
            "claude",
        )

        self.assertEqual(
            result["verified_gates"],
            ["safety"],
        )

    def test_no_approval_inheritance(self):
        result = self.store.handoff(
            "gemini",
            "manual",
        )

        self.assertFalse(
            result["approval_granted"]
        )

        self.assertFalse(
            result["execution_authorized"]
        )

    def test_invalid_provider(self):
        with self.assertRaises(ValueError):
            self.store.handoff(
                "unknown",
                "manual",
            )

    def test_invalid_handoff_reason(self):
        with self.assertRaises(ValueError):
            self.store.handoff(
                "claude",
                "bypass_approval",
            )

    def test_writer_lock(self):
        directory = self.root / "workspace-lock"

        with workspace_writer_lock(directory):
            with self.assertRaisesRegex(
                RuntimeError,
                "WORKSPACE_WRITER_BUSY",
            ):
                with workspace_writer_lock(directory):
                    pass

        with workspace_writer_lock(directory):
            pass

    def test_state_lock(self):
        with self.store.lock():
            with self.assertRaisesRegex(
                RuntimeError,
                "TASK_STATE_BUSY",
            ):
                self.store.read()

    def test_evidence_symlink_rejected(self):
        path = self.root / "link.log"
        path.symlink_to(self.evidence)

        with self.assertRaises(ValueError):
            self.store.record_gate(
                "safety",
                "PASS",
                0,
                path,
                self.inputs,
            )

    def test_evidence_hardlink_rejected(self):
        path = self.root / "hardlink.log"
        os.link(self.evidence, path)

        with self.assertRaises(ValueError):
            self.store.record_gate(
                "safety",
                "PASS",
                0,
                path,
                self.inputs,
            )

    def test_state_symlink_rejected(self):
        path = self.store.state_path
        target = self.root / "external.json"

        path.rename(target)
        path.symlink_to(target)

        with self.assertRaises(OSError):
            self.store.read()

    def test_revision_increments(self):
        before = self.store.read()["revision"]
        self.record()
        after = self.store.read()["revision"]

        self.assertEqual(after, before + 1)


if __name__ == "__main__":
    unittest.main()
