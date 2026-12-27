import tempfile
import unittest
from pathlib import Path

from source_intelligence import build_index, search


class SourceIntelligenceTest(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.base = Path(self.temp.name)
        self.root = self.base / "source"
        self.addon = self.root / "max_demo"
        self.addon.mkdir(parents=True)
        self.db = self.base / "index.sqlite"

        (self.addon / "__manifest__.py").write_text(
            "{'name': 'Demo', 'version': '19.0.1.0.0', "
            "'depends': ['sale']}"
        )

        (self.addon / "models.py").write_text(
            "from odoo import models, fields\n"
            "class Demo(models.Model):\n"
            "    _inherit = 'sale.order'\n"
            "    x_ratio = fields.Float()\n"
            "    def action_demo(self):\n"
            "        return True\n"
        )

        (self.addon / "views.xml").write_text(
            '<odoo><record id="demo_view" '
            'model="ir.ui.view">'
            '<xpath expr="//field" position="after"/>'
            '</record></odoo>'
        )

    def test_manifest(self):
        result = build_index(self.root, self.db)
        self.assertEqual(result["addons"], 1)
        self.assertEqual(result["errors"], 0)
        self.assertEqual(
            len(search(self.db, "max_demo", "addon")), 1
        )

    def test_model(self):
        build_index(self.root, self.db)
        self.assertEqual(
            len(search(self.db, "sale.order", "model")), 1
        )

    def test_field(self):
        build_index(self.root, self.db)
        self.assertEqual(
            len(search(self.db, "x_ratio", "field")), 1
        )

    def test_method(self):
        build_index(self.root, self.db)
        self.assertEqual(
            len(search(self.db, "action_demo", "method")), 1
        )

    def test_xml(self):
        build_index(self.root, self.db)
        self.assertEqual(
            len(search(self.db, "max_demo.demo_view", "xml_id")),
            1,
        )

    def test_no_code_execution(self):
        marker = self.base / "executed"
        (self.addon / "unsafe.py").write_text(
            "open(" + repr(str(marker)) + ", 'w').close()\n"
        )
        build_index(self.root, self.db)
        self.assertFalse(marker.exists())

    def test_existing_database_rejected(self):
        self.db.write_text("protected")
        with self.assertRaises(FileExistsError):
            build_index(self.root, self.db)
        self.assertEqual(self.db.read_text(), "protected")

    def test_symlink_skipped(self):
        outside = self.base / "external.py"
        outside.write_text(
            "class External:\n"
            "    _name = 'external.secret'\n"
        )
        (self.addon / "external.py").symlink_to(outside)
        build_index(self.root, self.db)
        self.assertEqual(
            search(self.db, "external.secret"), []
        )

    def test_invalid_source_reported(self):
        (self.addon / "broken.py").write_text("class :")
        result = build_index(self.root, self.db)
        self.assertEqual(result["errors"], 1)

    def test_xml_entity_rejected(self):
        (self.addon / "unsafe.xml").write_text(
            '<!DOCTYPE x [<!ENTITY a "unsafe">]>'
            '<x>&a;</x>'
        )
        result = build_index(self.root, self.db)
        self.assertEqual(result["errors"], 1)

    def test_sql_injection(self):
        build_index(self.root, self.db)
        self.assertEqual(
            search(self.db, "' OR 1=1 --"), []
        )

    def test_index_inside_source_rejected(self):
        with self.assertRaises(ValueError):
            build_index(
                self.root, self.root / "index.sqlite"
            )


if __name__ == "__main__":
    unittest.main()
