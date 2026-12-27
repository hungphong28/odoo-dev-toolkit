"""Static, read-only Odoo source discovery."""

import argparse
import ast
import json
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path


MAX_FILE_BYTES = 8 * 1024 * 1024
EXCLUDED = {
    ".git", ".venv", "venv", "node_modules",
    "__pycache__", ".cache", "filestore",
}


def literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        return None


def assignments(node):
    for item in node.body:
        if isinstance(item, ast.Assign):
            for target in item.targets:
                if isinstance(target, ast.Name):
                    yield target.id, item.value
        elif isinstance(item, ast.AnnAssign):
            if isinstance(item.target, ast.Name):
                yield item.target.id, item.value


def python_symbols(text):
    tree = ast.parse(text)

    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue

        values = dict(assignments(node))
        model = literal(values.get("_name"))
        inherit = literal(values.get("_inherit"))

        if not model and not inherit:
            continue

        owner = model or inherit

        yield (
            "model", str(owner), node.lineno,
            {"class": node.name, "inherit": inherit},
        )

        for name, value in assignments(node):
            if not isinstance(value, ast.Call):
                continue

            func = value.func

            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "fields"
            ):
                yield (
                    "field", name, value.lineno,
                    {"model": owner, "type": func.attr},
                )

        for item in node.body:
            if isinstance(
                item, (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                yield (
                    "method", item.name, item.lineno,
                    {"model": owner},
                )


def manifest_symbols(text, addon):
    data = ast.literal_eval(text)

    if not isinstance(data, dict):
        raise ValueError("Manifest is not a dictionary")

    yield (
        "addon", addon, 1,
        {
            "version": data.get("version"),
            "depends": data.get("depends", []),
        },
    )


def xml_symbols(text, addon):
    upper = text.upper()

    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("XML DTD/entity declarations rejected")

    root = ET.fromstring(text)

    for element in root.iter():
        xml_id = element.get("id")

        if xml_id:
            full_id = (
                xml_id if "." in xml_id
                else addon + "." + xml_id
            )

            yield (
                "xml_id", full_id, None,
                {
                    "tag": element.tag,
                    "model": element.get("model"),
                },
            )

        if element.tag == "xpath":
            yield (
                "xpath", element.get("expr", ""), None,
                {"position": element.get("position")},
            )


def discover_addons(root):
    import os

    for directory, dirs, files in os.walk(
        root, followlinks=False
    ):
        dirs[:] = sorted(
            name for name in dirs
            if name not in EXCLUDED
            and not (Path(directory) / name).is_symlink()
        )

        manifest = Path(directory) / "__manifest__.py"

        if (
            "__manifest__.py" in files
            and not manifest.is_symlink()
        ):
            yield Path(directory)
            dirs[:] = []


def source_files(addon):
    import os

    for directory, dirs, files in os.walk(
        addon, followlinks=False
    ):
        dirs[:] = sorted(
            name for name in dirs
            if name not in EXCLUDED
            and not (Path(directory) / name).is_symlink()
        )

        for name in sorted(files):
            path = Path(directory) / name

            if path.is_symlink() or not path.is_file():
                continue

            if path.suffix in {".py", ".xml"}:
                yield path


def build_index(root, database):
    root = Path(root).resolve(strict=True)
    database = Path(database).absolute()

    if not root.is_dir():
        raise ValueError("Source root must be a directory")

    if database.exists() or database.is_symlink():
        raise FileExistsError(database)

    if root == database or root in database.parents:
        raise ValueError("Index must be outside source root")

    import os

    fd = os.open(
        database,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
    )
    os.close(fd)

    db = sqlite3.connect(database)

    counts = {
        "addons": 0,
        "files": 0,
        "symbols": 0,
        "errors": 0,
    }

    try:
        db.executescript("""
            CREATE TABLE symbols (
                addon TEXT NOT NULL,
                path TEXT NOT NULL,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                line INTEGER,
                metadata TEXT NOT NULL
            );

            CREATE INDEX symbols_name
                ON symbols(name);

            CREATE INDEX symbols_kind
                ON symbols(kind);

            CREATE TABLE errors (
                path TEXT NOT NULL,
                message TEXT NOT NULL
            );
        """)

        for addon in discover_addons(root):
            counts["addons"] += 1

            for path in source_files(addon):
                relative = str(path.relative_to(root))
                counts["files"] += 1

                try:
                    if path.stat().st_size > MAX_FILE_BYTES:
                        raise ValueError("File exceeds size limit")

                    text = path.read_text(encoding="utf-8")

                    if path.name == "__manifest__.py":
                        records = manifest_symbols(
                            text, addon.name
                        )
                    elif path.suffix == ".py":
                        records = python_symbols(text)
                    else:
                        records = xml_symbols(
                            text, addon.name
                        )

                    rows = [
                        (
                            addon.name, relative,
                            kind, name, line,
                            json.dumps(meta, ensure_ascii=False),
                        )
                        for kind, name, line, meta in records
                    ]

                    db.executemany(
                        "INSERT INTO symbols VALUES (?,?,?,?,?,?)",
                        rows,
                    )

                    counts["symbols"] += len(rows)

                except (
                    SyntaxError, ValueError, TypeError,
                    UnicodeError, OSError, ET.ParseError,
                ) as exc:
                    db.execute(
                        "INSERT INTO errors VALUES (?,?)",
                        (relative, type(exc).__name__),
                    )
                    counts["errors"] += 1

        db.commit()

    except BaseException:
        db.close()
        database.unlink(missing_ok=True)
        raise

    finally:
        db.close()

    return counts


def search(database, query, kind=None, limit=30):
    if not 1 <= limit <= 200:
        raise ValueError("Limit must be between 1 and 200")

    path = Path(database).resolve(strict=True)

    db = sqlite3.connect(
        path.as_uri() + "?mode=ro", uri=True
    )

    db.row_factory = sqlite3.Row

    try:
        sql = """
            SELECT addon, path, kind, name, line, metadata
            FROM symbols
            WHERE instr(lower(name), lower(?)) > 0
        """

        params = [query]

        if kind:
            sql += " AND kind = ?"
            params.append(kind)

        sql += """
            ORDER BY
                CASE WHEN name = ? THEN 0 ELSE 1 END,
                addon, path, name
            LIMIT ?
        """

        params.extend([query, limit])

        return [
            dict(row)
            for row in db.execute(sql, params)
        ]

    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(
        dest="command", required=True
    )

    build = commands.add_parser("build")
    build.add_argument("source")
    build.add_argument("database")

    find = commands.add_parser("search")
    find.add_argument("database")
    find.add_argument("query")
    find.add_argument("--kind")
    find.add_argument("--limit", type=int, default=30)

    args = parser.parse_args()

    if args.command == "build":
        result = build_index(args.source, args.database)
    else:
        result = search(
            args.database, args.query,
            args.kind, args.limit,
        )

    print(json.dumps(result, indent=2, ensure_ascii=False))

    if args.command == "build":
        if result["errors"] or not result["addons"]:
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
