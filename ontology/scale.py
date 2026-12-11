"""Shared limits for industry-scale (multi‑GB / 100M+ row) ontologies.

Every interactive page (Knowledge graph, Semantic, Context, Ask, Validate)
must stay responsive when warehouses are huge. Full-table scans belong in
background jobs or on-demand detail views — never on first paint.

Conventions:
* SAMPLE_ROWS — subquery cap for orphan / uniqueness / distinct checks
* LIVE_SCAN_ROWS — above this, skip live aggregates on list/overview pages
* Prefer materialised ``src_<slug>__<table>`` copies when an origin file is gone
"""

from __future__ import annotations

SAMPLE_ROWS = 40_000
LIVE_SCAN_ROWS = 250_000
SEARCH_TEXT_COLS = 2          # ILIKE columns per set on huge tables
INSIGHTS_TTL_S = 120
VALIDATE_TTL_S = 180


def sample_ref(ref: str, col: str | None = None, n: int = SAMPLE_ROWS) -> str:
    """SQL subquery: at most ``n`` non-null values from a table/column."""
    from knowledge_graph.build import qi
    if col:
        return (f"(SELECT {qi(col)} AS k FROM {ref} "
                f"WHERE {qi(col)} IS NOT NULL LIMIT {int(n)})")
    return f"(SELECT * FROM {ref} LIMIT {int(n)})"


def is_huge(rows: int | None, cap: int = LIVE_SCAN_ROWS) -> bool:
    return int(rows or 0) > int(cap)


def row_counts(graph, sets: dict) -> dict[str, int]:
    """count(*) per set member; DuckDB usually answers from metadata."""
    out: dict[str, int] = {}
    for member, s in sets.items():
        n = s.get("records")
        if n is None:
            try:
                n = int(graph.sql(f"SELECT count(*) FROM {s['ref']}")[0][0])
            except Exception:                      # noqa: BLE001
                n = LIVE_SCAN_ROWS + 1
            s["records"] = n
        out[member] = int(n)
    return out
