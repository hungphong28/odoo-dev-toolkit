import pathlib
import tempfile
import unittest

from unittest.mock import patch

from source_graph import refresh
from context_optimizer import encoded

from unified_task_context import retrieve


class UnifiedContextTest(unittest.TestCase):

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
            + "\n".join(
                f"    def benchmark_method_{i}(self):\n"
                f"        return {i}\n"
                for i in range(250)
            )
        )

        self.db = base / "graph.sqlite"
        refresh(self.root, self.db)

    def test_exhaustive_multi_query(self):
        result = retrieve(
            self.root, self.db,
            ["benchmark_method", "benchmark_method_1"],
            radius=0,
        )

        self.assertEqual(
            result["query_metrics"][0]["matched_symbols"],
            250,
        )

        self.assertEqual(result["emitted_records"], 250)
        self.assertTrue(result["complete"])
        self.assertGreater(
            result["cross_query_duplicates"], 0
        )

    def test_page_budget(self):
        result = retrieve(
            self.root, self.db,
            ["benchmark_method"],
            max_bytes=1024, radius=0,
        )

        self.assertGreater(len(result["pages"]), 1)

        self.assertTrue(all(
            len(encoded(page)) <= 1024
            for page in result["pages"]
        ))

        self.assertEqual(result["emitted_records"], 250)

    def test_missing_query(self):
        result = retrieve(
            self.root, self.db,
            ["benchmark_method", "missing_symbol"],
        )

        self.assertEqual(
            result["missing"], ["missing_symbol"]
        )

        self.assertFalse(result["complete"])

    def test_empty_result(self):
        result = retrieve(
            self.root, self.db, ["missing_symbol"]
        )

        self.assertFalse(result["complete"])
        self.assertEqual(result["pages"], [])

    def test_query_dedup(self):
        result = retrieve(
            self.root, self.db,
            ["benchmark_method", " benchmark_method "],
        )

        self.assertEqual(len(result["queries"]), 1)
        self.assertEqual(len(result["query_metrics"]), 1)

    def test_oversized(self):
        self.source.write_text(
            "class FixtureModel:\n"
            "    _name = 'fixture.model'\n\n"
            "    def oversized_method(self):\n"
            "        return "
            + repr("x" * 5000) + "\n"
        )

        refresh(self.root, self.db)

        result = retrieve(
            self.root, self.db,
            ["oversized_method"],
            max_bytes=1024,
        )

        self.assertFalse(result["complete"])
        self.assertEqual(result["oversized_records"], 1)
        self.assertEqual(
            result["limited"], ["oversized_method"]
        )

    def test_stale(self):
        self.source.write_text("changed = True\n")

        with self.assertRaisesRegex(
            ValueError, "STALE_INDEX"
        ):
            retrieve(
                self.root, self.db,
                ["benchmark_method"],
            )

    def test_cross_query_drift(self):
        from exhaustive_context import retrieve as real

        def changed(*args, **kwargs):
            result = real(*args, **kwargs)
            self.source.write_text("changed = True\n")
            return result

        with patch(
            "unified_task_context.exhaustive",
            side_effect=changed,
        ):
            with self.assertRaisesRegex(
                ValueError, "STALE_INDEX"
            ):
                retrieve(
                    self.root, self.db,
                    ["benchmark_method"],
                )

    def test_invalid_input(self):
        for queries in (
            [],
            "",
            [" "],
            [None],
            ["x"] * 33,
        ):
            with self.subTest(queries=queries):
                with self.assertRaises(ValueError):
                    retrieve(
                        self.root, self.db, queries
                    )

    def test_no_external_authority(self):
        result = retrieve(
            self.root, self.db,
            ["benchmark_method"],
        )

        self.assertFalse(
            result["external_transfer_authorized"]
        )

        self.assertFalse(
            result["semantic_completeness_verified"]
        )

        self.assertTrue(result["static_only"])


if __name__ == "__main__":
    unittest.main()
