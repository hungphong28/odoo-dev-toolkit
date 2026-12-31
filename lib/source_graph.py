"""Static Odoo source graph and bounded context retrieval."""

import argparse
import ast
import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import stat
from xml.etree.ElementTree import ParseError
from pathlib import Path

from source_intelligence import (
    discover_addons,
    manifest_symbols,
    python_symbols,
    xml_symbols,
    EXCLUDED,
    MAX_FILE_BYTES,
)

SCHEMA_VERSION = 2
SUFFIXES = {".py", ".xml", ".csv", ".js", ".ts"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_read(path):
    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
    )
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Not a regular file")
        if info.st_nlink != 1:
            raise ValueError("Hardlinked source rejected")
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError("Source exceeds size limit")
        data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("Source exceeds size limit")
        return data


def files_for(addon):
    def fail(error):
        raise error

    for directory, dirs, files in os.walk(
        addon, followlinks=False, onerror=fail
    ):
        dirs[:] = sorted(
            name for name in dirs
            if name not in EXCLUDED
            and not (Path(directory) / name).is_symlink()
        )

        for name in sorted(files):
            path = Path(directory) / name
            if (
                path.suffix in SUFFIXES
                and not path.is_symlink()
                and path.is_file()
            ):
                yield path


def extra_python(text):
    tree = ast.parse(text)

    class Relations(ast.NodeVisitor):
        def __init__(self):
            self.stack = []
            self.rows = []
        def visit_FunctionDef(self, node):
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()
        visit_AsyncFunctionDef = visit_FunctionDef
        visit_ClassDef = visit_FunctionDef
        def add(self, kind, name, node):
            self.rows.append((kind, name, node.lineno,
                              {"caller": ".".join(self.stack) or "<module>", "static": True}))
        def visit_Import(self, node):
            for alias in node.names:
                self.add("python_import_candidate", alias.name, node)
        def visit_ImportFrom(self, node):
            for alias in node.names:
                self.add("python_import_candidate", "."*node.level + (node.module or "") + "." + alias.name, node)
        def visit_Call(self, node):
            target = node.func
            parts = []
            while isinstance(target, ast.Attribute):
                parts.append(target.attr)
                target = target.value
            if isinstance(target, ast.Name):
                self.add("python_call_candidate", ".".join([target.id]+parts[::-1]), node)
            self.generic_visit(node)
    visitor = Relations()
    visitor.visit(tree)
    yield from visitor.rows

    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue

        for decorator in node.decorator_list:
            target = (
                decorator.func
                if isinstance(decorator, ast.Call)
                else decorator
            )

            if (
                isinstance(target, ast.Attribute)
                and target.attr == "route"
            ):
                route = None
                if (
                    isinstance(decorator, ast.Call)
                    and decorator.args
                ):
                    try:
                        route = ast.literal_eval(
                            decorator.args[0]
                        )
                    except (ValueError, TypeError):
                        pass

                yield (
                    "controller",
                    node.name,
                    node.lineno,
                    {"route": route, "static": True},
                )


def extra_xml(text, addon):
    import xml.etree.ElementTree as ET

    # Reuse P041 XML safety checks.
    list(xml_symbols(text, addon))
    root = ET.fromstring(text)

    kinds = {
        "ir.rule": "record_rule",
        "ir.cron": "cron",
        "ir.ui.view": "view",
        "res.groups": "security_group",
        "ir.actions.server": "server_action",
    }

    for element in root.iter("record"):
        model = element.get("model")
        record_id = element.get("id")

        if model not in kinds or not record_id:
            continue

        fields = {}

        for field in element.findall("field"):
            name = field.get("name")
            if name:
                fields[name] = {
                    "ref": field.get("ref"),
                    "eval": field.get("eval"),
                    "text": (field.text or "").strip(),
                }

        yield (
            kinds[model],
            record_id if "." in record_id
            else addon + "." + record_id,
            None,
            fields,
        )

    for element in root.iter():
        ref = element.get("ref")
        if ref:
            yield (
                "xml_reference", ref, None, {}
            )

        template = element.get("t-name")
        if template:
            yield (
                "owl_template", template, None, {}
            )


def parse_file(path, data, addon):
    if path.suffix == ".csv" and path.name != "ir.model.access.csv":
        return  # Inventory only; not an ACL source.
    text = data.decode("utf-8-sig")

    if path.name == "__manifest__.py":
        yield from manifest_symbols(text, addon)

    elif path.suffix == ".py":
        yield from python_symbols(text)
        yield from extra_python(text)

    elif path.suffix == ".xml":
        yield from xml_symbols(text, addon)
        yield from extra_xml(text, addon)

    elif path.name == "ir.model.access.csv":
        reader = csv.DictReader(io.StringIO(text))

        aliases = {
            "model_id/id": "model_id:id",
            "group_id/id": "group_id:id",
        }

        headers = reader.fieldnames or []
        normalized = [aliases.get(h, h) for h in headers]

        if len(normalized) != len(set(normalized)):
            raise ValueError("Ambiguous ACL schema")

        reader.fieldnames = normalized

        required = {
            "id", "model_id:id", "group_id:id",
            "perm_read", "perm_write",
            "perm_create", "perm_unlink",
        }

        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Unsupported ACL schema")

        for row in reader:
            if not row.get("id"):
                raise ValueError("Missing ACL identifier")

            for key in (
                "perm_read", "perm_write",
                "perm_create", "perm_unlink",
            ):
                if row.get(key) not in {"0", "1"}:
                    raise ValueError("Invalid ACL permission")

            yield (
                "acl",
                row["id"],
                reader.line_num,
                row,
            )

    elif path.suffix in {".js", ".ts"}:
        # Candidate discovery only, not a JS parser.
        pattern = re.compile(
            r"\bclass\s+([A-Za-z_$][\w$]*)"
        )

        for line_no, line in enumerate(
            text.splitlines(), 1
        ):
            for match in pattern.finditer(line):
                yield (
                    "js_class_candidate",
                    match.group(1),
                    line_no,
                    {"verified": False},
                )


def engine_revision():
    here = Path(__file__).resolve()
    core = here.with_name("source_intelligence.py")

    return digest(
        here.read_bytes() + b"\0" + core.read_bytes()
    )


def open_index(root, database):
    root = Path(root).resolve(strict=True)
    database = Path(database)

    if database.is_symlink():
        raise ValueError("Index symlink rejected")

    database = database.resolve()

    if root == database or root in database.parents:
        raise ValueError("Index must be outside source")

    if not database.exists():
        fd = os.open(
            database,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        os.close(fd)

    info = database.stat()

    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise ValueError("Unsafe index permissions")

    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row

    try:
        db.execute("PRAGMA foreign_keys=ON")

        db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS files (
                path TEXT PRIMARY KEY,
                addon TEXT NOT NULL,
                sha256 TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS parse_errors (
                path TEXT PRIMARY KEY REFERENCES files(path) ON DELETE CASCADE,
                error_type TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS symbols (
                path TEXT NOT NULL
                    REFERENCES files(path)
                    ON DELETE CASCADE,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                line INTEGER,
                metadata TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS symbol_name
                ON symbols(name);

            CREATE INDEX IF NOT EXISTS symbol_path
                ON symbols(path);
        """)

        expected = {
            "schema": str(SCHEMA_VERSION),
            "root": str(root),
            "engine": engine_revision(),
        }

        current = dict(
            db.execute(
                "SELECT key,value FROM metadata"
            ).fetchall()
        )

        if current and current != expected:
            raise ValueError(
                "Index identity changed; use a new index"
            )

        if not current:
            db.executemany(
                "INSERT INTO metadata VALUES (?,?)",
                expected.items(),
            )
            db.commit()

        return root, db

    except BaseException:
        db.close()
        raise


def refresh(root, database, allow_partial=False):
    root, db = open_index(root, database)

    stats = {
        "added": 0,
        "changed": 0,
        "reused": 0,
        "removed": 0,
        "addons": 0,
    }

    try:
        db.execute("BEGIN IMMEDIATE")

        previous = {
            row["path"]: row["sha256"]
            for row in db.execute(
                "SELECT path,sha256 FROM files"
            )
        }

        failed = {row[0] for row in db.execute("SELECT path FROM parse_errors")}
        seen = set()
        names = set()

        for addon in discover_addons(root):
            if addon.name in names:
                raise ValueError(
                    "Duplicate addon: " + addon.name
                )

            names.add(addon.name)
            stats["addons"] += 1

            for path in files_for(addon):
                relative = path.relative_to(root).as_posix()
                seen.add(relative)

                data = safe_read(path)
                sha = digest(data)

                if previous.get(relative) == sha and relative not in failed:
                    stats["reused"] += 1
                    continue

                error = None
                try:
                    records = list(parse_file(path, data, addon.name))
                except (SyntaxError, ValueError, ParseError, csv.Error) as exc:
                    if not allow_partial:
                        raise
                    error = type(exc).__name__
                    records = []

                db.execute(
                    "DELETE FROM files WHERE path=?",
                    (relative,),
                )

                db.execute(
                    "INSERT INTO files VALUES (?,?,?)",
                    (relative, addon.name, sha),
                )

                if error:
                    db.execute("INSERT INTO parse_errors VALUES (?,?)", (relative, error))

                db.executemany(
                    "INSERT INTO symbols VALUES (?,?,?,?,?)",
                    [
                        (
                            relative, kind, name, line,
                            json.dumps(meta, ensure_ascii=False),
                        )
                        for kind, name, line, meta in records
                    ],
                )

                key = (
                    "changed" if relative in previous
                    else "added"
                )
                stats[key] += 1

        if not stats["addons"]:
            raise ValueError("No addons discovered")

        for relative in set(previous) - seen:
            db.execute(
                "DELETE FROM files WHERE path=?",
                (relative,),
            )
            stats["removed"] += 1

        stats["errors"] = [dict(row) for row in db.execute(
            "SELECT path,sha256,error_type FROM parse_errors JOIN files USING(path) ORDER BY path"
        )]
        stats["status"] = "PARTIAL" if stats["errors"] else "PASS"
        db.commit()

        stats["symbols"] = db.execute(
            "SELECT count(*) FROM symbols"
        ).fetchone()[0]

        return stats

    except BaseException:
        db.rollback()
        raise

    finally:
        db.close()


def readonly(database):
    path = Path(database)

    if path.is_symlink():
        raise ValueError("Index symlink rejected")

    path = path.resolve(strict=True)

    db = sqlite3.connect(
        path.as_uri() + "?mode=ro", uri=True
    )
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        identity = dict(db.execute("SELECT key,value FROM metadata"))
        if identity.get("schema") != str(SCHEMA_VERSION) or identity.get("engine") != engine_revision():
            raise ValueError("Index identity changed; use a new index")
        if db.execute("SELECT 1 FROM parse_errors LIMIT 1").fetchone():
            raise ValueError("Partial index: query blocked; inspect status and repair source")
        return db
    except BaseException:
        db.close()
        raise


def impact(database, addon):
    db = readonly(database)

    try:
        graph = {}

        for row in db.execute("""
            SELECT files.addon, symbols.metadata
            FROM symbols JOIN files USING(path)
            WHERE symbols.kind='addon'
        """):
            meta = json.loads(row["metadata"])
            deps = meta.get("depends", [])

            if not isinstance(deps, list):
                raise ValueError("Invalid dependency list")

            graph[row["addon"]] = set(deps)

        if addon not in graph:
            raise ValueError("Unknown addon")

        reverse = {}

        for name, dependencies in graph.items():
            for dependency in dependencies:
                reverse.setdefault(
                    dependency, set()
                ).add(name)

        def closure(edges, start):
            visited = {start}
            pending = [start]

            while pending:
                node = pending.pop()
                for other in edges.get(node, set()):
                    if other not in visited:
                        visited.add(other)
                        pending.append(other)

            return sorted(visited - {start})

        upstream = closure(graph, addon)

        return {
            "addon": addon,
            "dependencies": upstream,
            "dependents": closure(reverse, addon),
            "external_dependencies": sorted(
                set(upstream) - set(graph)
            ),
            "static_only": True,
        }

    finally:
        db.close()


def context(database, query, max_bytes=12000):
    if not query.strip():
        raise ValueError("Empty query")

    if not 256 <= max_bytes <= 200000:
        raise ValueError("Invalid context budget")

    db = readonly(database)

    try:
        rows = db.execute("""
            SELECT
                files.addon,
                files.path,
                files.sha256,
                symbols.kind,
                symbols.name,
                symbols.line
            FROM symbols JOIN files USING(path)
            WHERE symbols.kind NOT IN ('python_call_candidate','python_import_candidate')
              AND instr(lower(symbols.name), lower(?)) > 0
            ORDER BY
                CASE WHEN symbols.name=? THEN 0 ELSE 1 END,
                files.path, symbols.line
            LIMIT 200
        """, (query, query))

        result = {
            "query": query,
            "static_only": True,
            "truncated": False,
            "records": [],
        }

        def size(value):
            return len(
                json.dumps(
                    value, ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            )

        if size(result) > max_bytes:
            raise ValueError("Query exceeds context budget")

        for row in rows:
            result["records"].append(dict(row))

            if size(result) > max_bytes:
                result["records"].pop()
                result["truncated"] = True
                break

        if len(result["records"]) == 200:
            result["truncated"] = True

        return result

    finally:
        db.close()


def relations(database, query, max_bytes=12000):
    """Bounded static candidates, not resolved runtime calls."""
    if not isinstance(query,str) or not query.strip() or len(query)>240 or not 256<=max_bytes<=200000:
        raise ValueError("Invalid relation query")
    db=readonly(database)
    result={"query":query,"static_only":True,"resolved":False,"truncated":False,"records":[]}
    def size():
        return len(json.dumps(result,ensure_ascii=False,separators=(",",":")).encode())
    try:
        if size()>max_bytes: raise ValueError("Query exceeds budget")
        rows=db.execute("""SELECT files.path, files.sha256, symbols.kind, symbols.name, symbols.line, symbols.metadata
            FROM symbols JOIN files USING(path)
            WHERE symbols.kind IN ('python_call_candidate','python_import_candidate')
              AND (instr(lower(symbols.name),lower(?))>0 OR instr(lower(json_extract(symbols.metadata,'$.caller')),lower(?))>0)
            ORDER BY files.path,symbols.line,symbols.name LIMIT 201""",(query,query))
        for row in rows:
            item=dict(row)
            item["caller"]=json.loads(item.pop("metadata"))["caller"]
            result["records"].append(item)
            if len(result["records"])>200 or size()>max_bytes:
                result["records"].pop();result["truncated"]=True;break
        return result
    finally: db.close()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(
        dest="command", required=True
    )

    build = commands.add_parser("refresh")
    build.add_argument("source")
    build.add_argument("database")
    build.add_argument("--allow-partial", action="store_true")

    graph = commands.add_parser("impact")
    graph.add_argument("database")
    graph.add_argument("addon")

    find = commands.add_parser("context")
    find.add_argument("database")
    find.add_argument("query")
    find.add_argument(
        "--max-bytes", type=int, default=12000
    )

    rel = commands.add_parser("relations")
    rel.add_argument("database")
    rel.add_argument("query")
    rel.add_argument("--max-bytes",type=int,default=12000)

    args = parser.parse_args()

    if args.command == "refresh":
        result = refresh(args.source, args.database, args.allow_partial)
    elif args.command == "impact":
        result = impact(args.database, args.addon)
    elif args.command == "relations":
        result = relations(args.database,args.query,args.max_bytes)
    else:
        result = context(
            args.database, args.query, args.max_bytes
        )

    print(json.dumps(
        result, ensure_ascii=False,
        separators=(",", ":"),
    ))
    return 3 if result.get("status") == "PARTIAL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
