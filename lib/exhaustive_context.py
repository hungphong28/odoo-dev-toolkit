"""Exhaustive static symbol retrieval with bounded pages."""

from context_optimizer import (
    encoded, source_bytes, sha256, verify_identity,
)
from source_graph import readonly


def retrieve(root, database, query,
             max_bytes=65536, radius=12):

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Invalid query")

    if len(query) > 1024:
        raise ValueError("Query too long")

    if type(max_bytes) is not int:
        raise ValueError("Invalid budget")

    if not 1024 <= max_bytes <= 200000:
        raise ValueError("Invalid budget")

    if type(radius) is not int or not 0 <= radius <= 100:
        raise ValueError("Invalid radius")

    verify_identity(root, database)

    db = readonly(database)

    pages = []
    page = {"records": []}
    seen = set()
    hashes = {}
    oversized = []
    matched = 0
    duplicates = 0
    current_path = None
    lines = None

    try:
        # readonly() already owns the read snapshot.

        expected = db.execute("""
            SELECT count(*)
            FROM symbols JOIN files USING(path)
            WHERE instr(lower(symbols.name), lower(?)) > 0
        """, (query,)).fetchone()[0]

        cursor = db.execute("""
            SELECT files.addon, files.path,
                   files.sha256, symbols.kind,
                   symbols.name, symbols.line
            FROM symbols JOIN files USING(path)
            WHERE instr(lower(symbols.name), lower(?)) > 0
            ORDER BY files.path, symbols.line,
                     symbols.kind, symbols.name
        """, (query,))

        while True:
            batch = cursor.fetchmany(128)

            if not batch:
                break

            for item in batch:
                matched += 1

                path = item["path"]
                digest = item["sha256"]

                if path in hashes and hashes[path] != digest:
                    raise ValueError("Inconsistent index digest")

                if current_path != path:
                    data = source_bytes(root, path)

                    if sha256(data) != digest:
                        raise ValueError("STALE_INDEX")

                    lines = data.decode(
                        "utf-8-sig"
                    ).splitlines()

                    current_path = path
                    hashes[path] = digest

                line = item["line"]

                if line is None:
                    start = 1
                    end = min(len(lines), 2 * radius + 1)
                    location = "file_preview"
                else:
                    if not 1 <= line <= len(lines):
                        raise ValueError("Invalid symbol location")

                    start = max(1, line - radius)
                    end = min(len(lines), line + radius)
                    location = "symbol_window"

                key = (path, start, end)

                if key in seen:
                    duplicates += 1
                    continue

                seen.add(key)

                record = {
                    "addon": item["addon"],
                    "path": path,
                    "kind": item["kind"],
                    "name": item["name"],
                    "sha256": digest,
                    "location": location,
                    "start_line": start,
                    "end_line": end,
                    "source": "\n".join(
                        lines[start - 1:end]
                    ),
                }

                if len(encoded({
                    "records": [record]
                })) > max_bytes:

                    oversized.append({
                        "path": path,
                        "start_line": start,
                        "end_line": end,
                    })

                    continue

                page["records"].append(record)

                if len(encoded(page)) > max_bytes:
                    page["records"].pop()
                    pages.append(page)
                    page = {"records": [record]}

        if page["records"]:
            pages.append(page)

        if matched != expected:
            raise ValueError("Index count mismatch")

        # Revalidate every matched source before returning.
        for path, digest in hashes.items():
            if sha256(source_bytes(root, path)) != digest:
                raise ValueError("STALE_INDEX")

        emitted = sum(
            len(p["records"]) for p in pages
        )

        if matched != emitted + duplicates + len(oversized):
            raise ValueError("Record accounting mismatch")

        if any(len(encoded(p)) > max_bytes for p in pages):
            raise ValueError("Page budget exceeded")

        return {
            "query": query,
            "pages": pages,
            "matched_symbols": matched,
            "emitted_records": emitted,
            "duplicate_windows": duplicates,
            "oversized_records": oversized,
            "verified_files": len(hashes),
            "source_verified": True,
            "index_exhausted": True,
            "complete": matched > 0 and not oversized,
            "static_only": True,
            "semantic_completeness_verified": False,
            "external_transfer_authorized": False,
        }

    finally:
        db.close()
