import ast
import re
import unittest
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

tree = ast.parse(
    (ROOT / "bin/max-browser-qa").read_text()
)

node = next(
    n for n in tree.body
    if isinstance(n, ast.FunctionDef)
    and n.name == "parse_config"
)

ns = {
    "require": require,
    "re": re,
    "urlsplit": urlsplit,
}

exec(
    compile(
        ast.Module(body=[node], type_ignores=[]),
        "<parse_config>",
        "exec",
    ),
    ns,
)

class TestBackendPath(unittest.TestCase):

    def config(self):
        return {
            "environment": "dev",
            "url": "https://example.test",
            "database": "qa",
            "odoo_version": 18,
        }

    def test_default(self):
        ns["parse_config"](self.config())

    def test_allowed(self):
        for path in ("/odoo", "/odoo/action-517"):
            cfg = self.config()
            cfg["backend_path"] = path
            ns["parse_config"](cfg)

    def test_denied(self):
        for path in (
            None, 517, "",
            "https://example.test/odoo",
            "//example.test/odoo",
            "/website/force/1",
            "/website/iframefallback",
            "/odoo/../website/force/1",
            "/odoo/%2e%2e",
            "/odoo/action-0",
            "/odoo/action--1",
            "/odoo/action-517?redirect=/",
            "/odoo/action-517#anything",
            "/odoo/action-517/extra",
            "/odoo/action-517\n",
        ):
            with self.subTest(path=path):
                cfg = self.config()
                cfg["backend_path"] = path
                with self.assertRaises(ValueError):
                    ns["parse_config"](cfg)

if __name__ == "__main__":
    unittest.main()
