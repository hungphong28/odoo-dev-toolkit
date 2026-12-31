import json
import tempfile
import unittest
from pathlib import Path

from source_graph import refresh, impact, context


class SourceGraphTest(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        self.base = Path(temp.name)
        self.root = self.base / "source"
        self.root.mkdir()
        self.db = self.base / "graph.sqlite"

        self.a = self.addon("max_a", ["sale"])
        self.b = self.addon("max_b", ["max_a"])
        self.c = self.addon("max_c", ["max_b"])

    def addon(self, name, depends):
        path = self.root / name
        path.mkdir()
        (path / "__manifest__.py").write_text(
            repr({"name": name, "depends": depends})
        )
        return path

    def test_dependency_graph(self):
        refresh(self.root, self.db)
        result = impact(self.db, "max_a")
        self.assertEqual(
            result["dependents"], ["max_b", "max_c"]
        )
        self.assertEqual(
            result["external_dependencies"], ["sale"]
        )

    def test_incremental_reuse(self):
        refresh(self.root, self.db)
        result = refresh(self.root, self.db)
        self.assertEqual(result["reused"], 3)
        self.assertEqual(result["changed"], 0)

    def test_changed_source(self):
        refresh(self.root, self.db)
        (self.a / "__manifest__.py").write_text(
            "{'name':'A','depends':['stock']}"
        )
        result = refresh(self.root, self.db)
        self.assertEqual(result["changed"], 1)
        self.assertEqual(
            impact(self.db, "max_a")["dependencies"],
            ["stock"],
        )

    def test_deleted_source(self):
        path = self.a / "demo.py"
        path.write_text(
            "class Demo:\n"
            "    _name = 'max.demo'\n"
        )
        refresh(self.root, self.db)
        path.unlink()
        result = refresh(self.root, self.db)
        self.assertEqual(result["removed"], 1)
        self.assertEqual(
            context(self.db, "max.demo")["records"], []
        )

    def test_acl(self):
        (self.a / "ir.model.access.csv").write_text(
            "id,model_id:id,group_id:id,"
            "perm_read,perm_write,perm_create,perm_unlink\n"
            "access_demo,model_demo,base.group_user,"
            "1,0,0,0\n"
        )
        refresh(self.root, self.db)
        result = context(self.db, "access_demo")
        self.assertEqual(
            result["records"][0]["kind"], "acl"
        )

    def test_xml_security_and_cron(self):
        (self.a / "data.xml").write_text(
            '<odoo>'
            '<record id="demo_rule" model="ir.rule"/>'
            '<record id="demo_cron" model="ir.cron"/>'
            '</odoo>'
        )
        refresh(self.root, self.db)
        kinds = {
            row["kind"]
            for row in context(
                self.db, "demo_"
            )["records"]
        }
        self.assertIn("record_rule", kinds)
        self.assertIn("cron", kinds)

    def test_controller(self):
        (self.a / "controller.py").write_text(
            "class Demo:\n"
            "    @http.route('/demo')\n"
            "    def demo_api(self):\n"
            "        pass\n"
        )
        refresh(self.root, self.db)
        self.assertEqual(
            context(self.db, "demo_api")
            ["records"][0]["kind"],
            "controller",
        )

    def test_frontend_candidates(self):
        (self.a / "demo.js").write_text(
            "class DemoWidget extends Component {}"
        )
        refresh(self.root, self.db)
        self.assertEqual(
            context(self.db, "DemoWidget")
            ["records"][0]["kind"],
            "js_class_candidate",
        )

    def test_context_budget(self):
        refresh(self.root, self.db)
        result = context(self.db, "max_", 256)
        size = len(json.dumps(
            result, ensure_ascii=False,
            separators=(",", ":"),
        ).encode())
        self.assertLessEqual(size, 256)
        self.assertTrue(result["truncated"])

    def test_failed_refresh_rollback(self):
        refresh(self.root, self.db)
        before = context(self.db, "max_a")

        (self.a / "broken.py").write_text("class :")

        with self.assertRaises(SyntaxError):
            refresh(self.root, self.db)

        self.assertEqual(
            context(self.db, "max_a"), before
        )

    def test_duplicate_addon_rejected(self):
        duplicate = self.root / "other" / "max_a"
        duplicate.mkdir(parents=True)
        (duplicate / "__manifest__.py").write_text("{}")

        with self.assertRaises(ValueError):
            refresh(self.root, self.db)

    def test_hardlink_rejected(self):
        import os

        external = self.base / "external.py"
        external.write_text("pass")
        os.link(external, self.a / "external.py")

        with self.assertRaises(ValueError):
            refresh(self.root, self.db)

    def test_root_mismatch_rejected(self):
        refresh(self.root, self.db)
        other = self.base / "other"
        other.mkdir()

        with self.assertRaises(ValueError):
            refresh(other, self.db)

    def test_partial_repair_and_no_stale_symbols(self):
        import sqlite3
        path = self.a / "demo.py"
        path.write_text("class Demo:\n    _name = 'max.demo'\n")
        refresh(self.root, self.db)
        path.write_text("class :")
        result = refresh(self.root, self.db, allow_partial=True)
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["errors"][0]["path"], "max_a/demo.py")
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM symbols WHERE path='max_a/demo.py'").fetchone()[0], 0)
        with self.assertRaisesRegex(ValueError, "Partial index"):
            context(self.db, "max.demo")
        with self.assertRaises(SyntaxError):
            refresh(self.root, self.db)
        path.write_text("pass")
        self.assertEqual(refresh(self.root, self.db)["status"], "PASS")

    def test_non_acl_binary_csv(self):
        (self.a / "data.csv").write_bytes(b"\xff\x00")
        self.assertEqual(refresh(self.root, self.db)["status"], "PASS")
        self.assertEqual(refresh(self.root, self.db)["reused"], 4)

    def test_partial_xml_deleted(self):
        path = self.a / "bad.xml"
        path.write_text("<odoo>")
        self.assertEqual(refresh(self.root, self.db, True)["status"], "PARTIAL")
        path.unlink()
        self.assertEqual(refresh(self.root, self.db)["status"], "PASS")

    def test_sql_injection(self):
        refresh(self.root, self.db)
        result = context(self.db, "' OR 1=1 --")
        self.assertEqual(result["records"], [])


if __name__ == "__main__":
    unittest.main()
