"""Multi-query exhaustive static context retrieval."""

from context_optimizer import (
    encoded,
    source_bytes,
    sha256,
    verify_identity,
)

from exhaustive_context import retrieve as exhaustive


def retrieve(root, database, queries,
             max_bytes=65536, radius=12):

    if not isinstance(queries, (list, tuple)):
        raise ValueError("Invalid queries")

    if not 1 <= len(queries) <= 32:
        raise ValueError("Invalid query count")

    if any(
        not isinstance(q, str)
        or not q.strip()
        or len(q) > 256
        for q in queries
    ):
        raise ValueError("Invalid query")

    if type(max_bytes) is not int:
        raise ValueError("Invalid budget")

    if not 1024 <= max_bytes <= 200000:
        raise ValueError("Invalid budget")

    if type(radius) is not int or not 0 <= radius <= 100:
        raise ValueError("Invalid radius")

    queries = list(dict.fromkeys(
        q.strip() for q in queries
    ))

    verify_identity(root, database)

    records = {}
    hashes = {}
    missing = []
    limited = []
    oversized = {}
    metrics = []

    for query in queries:
        result = exhaustive(
            root,
            database,
            query,
            max_bytes=max_bytes,
            radius=radius,
        )

        if not result["source_verified"]:
            raise ValueError("Unverified source")

        if not result["index_exhausted"]:
            raise ValueError("Index not exhausted")

        if result["matched_symbols"] == 0:
            missing.append(query)

        elif not result["complete"]:
            limited.append(query)

        for item in result["oversized_records"]:
            key = (
                item["path"],
                item["start_line"],
                item["end_line"],
            )
            oversized[key] = item

        for page in result["pages"]:
            for record in page["records"]:

                path = record["path"]
                digest = record["sha256"]

                if path in hashes and hashes[path] != digest:
                    raise ValueError("Source drift")

                hashes[path] = digest

                key = (
                    path,
                    digest,
                    record["start_line"],
                    record["end_line"],
                )

                if key in records:
                    if records[key]["source"] != record["source"]:
                        raise ValueError("Conflicting source")
                else:
                    records[key] = record

        metrics.append({
            "query": query,
            "matched_symbols":
                result["matched_symbols"],
            "emitted_records":
                result["emitted_records"],
            "duplicate_windows":
                result["duplicate_windows"],
            "oversized_records":
                len(result["oversized_records"]),
            "index_exhausted": True,
        })

    pages = []
    page = {"records": []}

    for record in records.values():
        page["records"].append(record)

        if len(encoded(page)) > max_bytes:
            page["records"].pop()

            if page["records"]:
                pages.append(page)

            page = {"records": [record]}

            if len(encoded(page)) > max_bytes:
                raise ValueError("Page budget exceeded")

    if page["records"]:
        pages.append(page)

    for path, digest in hashes.items():
        if sha256(source_bytes(root, path)) != digest:
            raise ValueError("STALE_INDEX")

    emitted = sum(
        len(p["records"]) for p in pages
    )

    if emitted != len(records):
        raise ValueError("Record accounting mismatch")

    if any(len(encoded(p)) > max_bytes for p in pages):
        raise ValueError("Page budget exceeded")

    total_query_records = sum(
        m["emitted_records"] for m in metrics
    )

    return {
        "queries": queries,
        "pages": pages,
        "query_metrics": metrics,
        "missing": missing,
        "limited": limited,
        "oversized_records": len(oversized),
        "oversized_details": list(oversized.values()),
        "matched_symbols": sum(
            m["matched_symbols"] for m in metrics
        ),
        "emitted_records": emitted,
        "cross_query_duplicates":
            total_query_records - emitted,
        "verified_files": len(hashes),
        "source_verified": True,
        "index_exhausted": True,
        "complete": bool(records)
            and not missing
            and not limited
            and not oversized,
        "static_only": True,
        "semantic_completeness_verified": False,
        "external_transfer_authorized": False,
    }
