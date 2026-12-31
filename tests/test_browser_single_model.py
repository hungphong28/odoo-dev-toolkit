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

class TestModelValidation(unittest.TestCase):

    def config(self, model):
        return {
            "environment": "dev",
            "url": "https://example.test",
            "database": "qa",
            "odoo_version": 18,
            "read_rpc": {
                "source_commit": "a" * 40,
                "methods": [
                    {
                        "model": model,
                        "method": "get_example",
                    }
                ],
            },
        }

    def test_valid_models(self):
        for model in ("website", "web_tour.tour", "res.partner"):
            with self.subTest(model=model):
                ns["parse_config"](self.config(model))

    def test_invalid_models(self):
        for model in (
            "*", "", ".website", "website.",
            "web..tour", "web/tour", "Website",
            "website*", "website;write",
        ):
            with self.subTest(model=model):
                with self.assertRaises(ValueError):
                    ns["parse_config"](self.config(model))

    def test_mutation_method_denied(self):
        cfg = self.config("website")
        for method in ("write", "create", "unlink"):
            cfg["read_rpc"]["methods"][0]["method"] = method
            with self.assertRaises(ValueError):
                ns["parse_config"](cfg)

if __name__ == "__main__":
    unittest.main()
