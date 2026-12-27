import pathlib
import tempfile
import unittest
import sqlite3

from source_graph import refresh
from context_optimizer import encoded
from exhaustive_context import retrieve


class ExhaustiveContext(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        base = pathlib.Path(self.temp.name)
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

        self.assertEqual(
            self.count("benchmark_method"), 250,
            "Fixture indexing contract failed",
        )

    def count(self, query):
        with sqlite3.connect(
            self.db.as_uri() + "?mode=ro",
            uri=True,
        ) as db:
            return db.execute("""
                SELECT count(*)
                FROM symbols
                WHERE kind='method'
                  AND instr(name, ?) > 0
            """, (query,)).fetchone()[0]

    def test_exceeds_200(self):
        result = retrieve(
            self.root, self.db,
            "benchmark_method", radius=0,
        )

        self.assertEqual(result["matched_symbols"], 250)
        self.assertEqual(result["emitted_records"], 250)
        self.assertTrue(result["complete"])

    def test_pagination(self):
        result = retrieve(
            self.root, self.db,
            "benchmark_method",
            max_bytes=1024, radius=0,
        )

        self.assertGreater(len(result["pages"]), 1)

        self.assertTrue(all(
            len(encoded(page)) <= 1024
            for page in result["pages"]
        ))

        self.assertEqual(
            sum(len(p["records"])
                for p in result["pages"]),
            250,
        )

    def test_missing(self):
        result = retrieve(
            self.root, self.db, "missing_symbol"
        )

        self.assertEqual(result["matched_symbols"], 0)
        self.assertFalse(result["complete"])

    def test_stale(self):
        self.source.write_text("changed = True\n")

        with self.assertRaisesRegex(
            ValueError, "STALE_INDEX"
        ):
            retrieve(
                self.root, self.db,
                "benchmark_method",
            )

    def test_invalid_budget(self):
        with self.assertRaises(ValueError):
            retrieve(
                self.root, self.db,
                "benchmark_method", max_bytes=10,
            )

    def test_oversized(self):
        self.source.write_text(
            "class FixtureModel:\n"
            "    _name = 'fixture.model'\n\n"
            "    def oversized_method(self):\n"
            "        return "
            + repr("x" * 5000) + "\n"
        )

        refresh(self.root, self.db)

        self.assertEqual(
            self.count("oversized_method"), 1
        )

        result = retrieve(
            self.root, self.db,
            "oversized_method", max_bytes=1024,
        )

        self.assertEqual(result["matched_symbols"], 1)
        self.assertFalse(result["complete"])
        self.assertEqual(
            len(result["oversized_records"]), 1
        )


if __name__ == "__main__":
    unittest.main()
