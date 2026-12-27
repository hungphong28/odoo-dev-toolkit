import os
import tempfile
import unittest
from pathlib import Path

from source_graph import refresh

from context_optimizer import (
    source_pack,
    source_bytes,
    summarize_log,
    benchmark_log,
    encoded,
)


class ContextOptimizerTest(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.base = Path(temp.name)
        self.root = self.base / "source"
        self.addon = self.root / "max_demo"
        self.addon.mkdir(parents=True)

        self.db = self.base / "index.sqlite"

        (self.addon / "__manifest__.py").write_text(
            "{'name':'Demo','depends':['sale']}"
        )

        self.model = self.addon / "models.py"

        self.model.write_text(
            "from odoo import models, fields\n"
            "class Demo(models.Model):\n"
            "    _inherit = 'sale.order'\n"
            "    x_ratio = fields.Float()\n"
            "    def action_demo(self):\n"
            "        return True\n"
        )

        refresh(self.root, self.db)

        self.log = self.base / "runtime.log"

        self.log.write_text(
            "ordinary progress message\n" * 1000
            + "ERROR: validation failed\n"
            + "Traceback (most recent call last):\n"
            + "ValueError: invalid state\n"
        )

    def test_exact_source(self):
        result = source_pack(
            self.root, self.db, "x_ratio"
        )
        self.assertTrue(result["source_verified"])
        self.assertIn(
            "x_ratio = fields.Float()",
            result["records"][0]["source"],
        )

    def test_stale_index(self):
        self.model.write_text(
            self.model.read_text() + "\n# changed\n"
        )
        with self.assertRaisesRegex(
            ValueError, "STALE_INDEX"
        ):
            source_pack(
                self.root, self.db, "x_ratio"
            )

    def test_refresh_after_change(self):
        self.model.write_text(
            self.model.read_text().replace(
                "fields.Float()", "fields.Integer()"
            )
        )
        refresh(self.root, self.db)

        result = source_pack(
            self.root, self.db, "x_ratio"
        )
        self.assertIn(
            "fields.Integer()",
            result["records"][0]["source"],
        )

    def test_source_budget(self):
        result = source_pack(
            self.root, self.db, "x_ratio",
            max_bytes=1024,
        )
        self.assertLessEqual(
            len(encoded(result)), 1024
        )

    def test_path_traversal(self):
        with self.assertRaises(ValueError):
            source_bytes(
                self.root, "../runtime.log"
            )

    def test_absolute_path(self):
        with self.assertRaises(ValueError):
            source_bytes(
                self.root, str(self.log)
            )

    def test_symlink(self):
        path = self.addon / "external.py"
        path.symlink_to(self.log)

        with self.assertRaises(ValueError):
            source_bytes(
                self.root, "max_demo/external.py"
            )

    def test_hardlink(self):
        path = self.addon / "external.py"
        os.link(self.log, path)

        with self.assertRaises(ValueError):
            source_bytes(
                self.root, "max_demo/external.py"
            )

    def test_root_mismatch(self):
        other = self.base / "other"
        other.mkdir()

        with self.assertRaises(ValueError):
            source_pack(
                other, self.db, "x_ratio"
            )

    def test_error_retained(self):
        result = summarize_log(self.log, 1)

        self.assertEqual(result["exit_code"], 1)

        self.assertTrue(any(
            "ERROR: validation failed" in row["text"]
            for row in result["records"]
        ))

    def test_log_budget(self):
        result = summarize_log(
            self.log, 1, max_bytes=1024
        )
        self.assertLessEqual(
            len(encoded(result)), 1024
        )

    def test_raw_log_unchanged(self):
        before = self.log.read_bytes()
        summarize_log(self.log, 1)
        self.assertEqual(
            self.log.read_bytes(), before
        )

    def test_benchmark(self):
        result = benchmark_log(self.log, 1)

        self.assertGreater(
            result["byte_reduction_percent"], 50
        )

        self.assertFalse(
            result["actual_model_tokens_measured"]
        )

    def test_invalid_budget(self):
        with self.assertRaises(ValueError):
            summarize_log(
                self.log, 1, max_bytes=100
            )

    def test_invalid_exit_code(self):
        with self.assertRaises(ValueError):
            summarize_log(self.log, -1)

    def test_no_match(self):
        result = source_pack(
            self.root, self.db, "nonexistent"
        )
        self.assertEqual(result["records"], [])


if __name__ == "__main__":
    unittest.main()
