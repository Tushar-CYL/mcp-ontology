"""Build governed metrics automatically from a loaded source's tables.

For a source ``S`` (schema ``src_S``) this writes ``semantic.metric_definition``
rows scoped by ``ontology_id = S``:

* a **count** metric per table;
* **total** and **average** metrics for every numeric-looking column;
* each metric records a **dimension** (a low-cardinality categorical column of
  its table) so the chat and reports can break it down into charts.

Columns are profiled on a sample, so a text column that holds numbers (common in
loaded CSVs) is still summed, and a low-cardinality text column becomes a
dimension. Every metric's ``base_sql`` is executable, read-only SQL.
"""

from __future__ import annotations

import re

from backend.app.db.engine import connect
from backend.app.ingest.source_loader import schema_name

_SAMPLE = 2000
_DIM_PREFERRED = ("status", "type", "category", "segment", "disposition", "result",
                  "outcome", "region", "country", "channel", "tier", "sex", "phase",
                  "severity", "role", "form", "loyalty_tier", "store_type")


def _title(name: str) -> str:
    return " ".join(w.capitalize() for w in name.replace("_", " ").split())


def _profile(con, schema: str, table: str, column: str) -> tuple[bool, int]:
    """(is_numeric, distinct_count) from a sample of the column."""
    q = (f'SELECT count(*) AS total, '
         f'count(*) FILTER (WHERE "{column}" ~ \'^-?[0-9]+(\\.[0-9]+)?$\') AS num, '
         f'count(DISTINCT "{column}") AS distinct '
         f'FROM (SELECT "{column}" FROM "{schema}"."{table}" '
         f'WHERE "{column}" IS NOT NULL LIMIT {_SAMPLE}) s')
    r = con.execute(q).fetchone()
    total = int(r["total"] or 0)
    is_numeric = total > 0 and int(r["num"] or 0) / total >= 0.9
    return is_numeric, int(r["distinct"] or 0)


def _best_dimension(profiles: list[dict]) -> str | None:
    cats = [p for p in profiles if not p["is_numeric"] and not p["column"].endswith("_id")
            and 2 <= p["distinct"] <= 40]
    if not cats:
        return None
    for want in _DIM_PREFERRED:
        for p in cats:
            if want in p["column"]:
                return p["column"]
    cats.sort(key=lambda p: p["distinct"])
    return cats[0]["column"]


def _second_dimension(profiles: list[dict], first: str | None) -> str | None:
    """A different categorical column, for cross-breakdowns (heatmaps)."""
    cats = [p for p in profiles if not p["is_numeric"] and not p["column"].endswith("_id")
            and 2 <= p["distinct"] <= 25 and p["column"] != first]
    if not cats:
        return None
    cats.sort(key=lambda p: p["distinct"])
    return cats[0]["column"]


def _numeric_expr(agg: str, column: str) -> str:
    guard = (f"CASE WHEN \"{column}\" ~ '^-?[0-9]+(\\.[0-9]+)?$' "
             f"THEN \"{column}\"::numeric END")
    return f"{agg}({guard})"


def _insert(con, source, name, title, base_sql, dimension, value_expr, dimension2=None):
    con.execute(
        "INSERT INTO semantic.metric_definition "
        "(metric_id, tenant_id, ontology_id, name, title, description, status, base_sql, value_expr, dimension, dimension2) "
        "VALUES (gen_random_uuid(), 'default', %s, %s, %s, %s, 'proposed', %s, %s, %s, %s) "
        "ON CONFLICT (ontology_id, name) DO UPDATE SET base_sql = EXCLUDED.base_sql, "
        "title = EXCLUDED.title, dimension = EXCLUDED.dimension, dimension2 = EXCLUDED.dimension2, "
        "value_expr = EXCLUDED.value_expr",
        [source, name, title, value_expr, base_sql, value_expr, dimension, dimension2])


def build_metrics(source: str) -> dict:
    schema = schema_name(source)
    made = 0
    with connect() as con:
        con.execute("ALTER TABLE semantic.metric_definition ADD COLUMN IF NOT EXISTS dimension TEXT")
        con.execute("ALTER TABLE semantic.metric_definition ADD COLUMN IF NOT EXISTS dimension2 TEXT")
        # a stable key per (ontology, name) so re-runs upsert
        con.execute("CREATE UNIQUE INDEX IF NOT EXISTS metric_def_ontology_name "
                    "ON semantic.metric_definition (ontology_id, name)")
        con.execute("DELETE FROM semantic.metric_definition WHERE ontology_id = %s", [source])

        cols = con.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = %s ORDER BY table_name, ordinal_position", [schema]).fetchall()
        tables: dict[str, list[str]] = {}
        for r in cols:
            tables.setdefault(r["table_name"], []).append(r["column_name"])
        if not tables:
            raise ValueError(f"source {source!r} has no loaded tables")

        for table, columns in tables.items():
            profiles = []
            for col in columns:
                is_num, distinct = _profile(con, schema, table, col)
                profiles.append({"column": col, "is_numeric": is_num, "distinct": distinct})
            dim = _best_dimension(profiles)
            dim2 = _second_dimension(profiles, dim)

            _insert(con, source, f"{source}_{table}_count",
                    f"Number of {_title(table)} records",
                    f'SELECT count(*)::bigint AS value FROM "{schema}"."{table}"',
                    dim, f"count of {table} records", dim2)
            made += 1
            for p in profiles:
                if p["is_numeric"] and not p["column"].endswith("_id"):
                    col = p["column"]
                    _insert(con, source, f"{source}_{table}_{col}_total",
                            f"Total {_title(col)}",
                            f'SELECT {_numeric_expr("sum", col)}::numeric AS value FROM "{schema}"."{table}"',
                            dim, f"the sum of {col} in {table}", dim2)
                    _insert(con, source, f"{source}_{table}_{col}_avg",
                            f"Average {_title(col)}",
                            f'SELECT {_numeric_expr("avg", col)}::numeric AS value FROM "{schema}"."{table}"',
                            dim, f"the average of {col} in {table}", dim2)
                    made += 2
        con.commit()
    return {"source": source, "metrics": made}


_FROM = re.compile(r'\bFROM\s+("?[\w]+"?\."?[\w]+"?)', re.IGNORECASE)


def backfill_dimensions(ontology: str) -> int:
    """Give existing metrics (e.g. hand-made CPG ones) a ``dimension`` and
    ``dimension2`` by profiling the table/view their own SQL reads. Only fills
    blanks; returns how many metrics were updated."""
    updated = 0
    with connect() as con:
        con.execute("ALTER TABLE semantic.metric_definition ADD COLUMN IF NOT EXISTS dimension TEXT")
        con.execute("ALTER TABLE semantic.metric_definition ADD COLUMN IF NOT EXISTS dimension2 TEXT")
        rows = con.execute(
            "SELECT name, base_sql FROM semantic.metric_definition "
            "WHERE ontology_id = %s AND (dimension IS NULL OR dimension2 IS NULL) "
            "AND base_sql IS NOT NULL", [ontology]).fetchall()
        cache: dict[str, tuple] = {}
        for r in rows:
            m = _FROM.search(r["base_sql"] or "")
            if not m:
                continue
            ref = m.group(1)
            schema, table = [p.strip('"') for p in ref.split(".", 1)]
            if ref not in cache:
                cols = [c["column_name"] for c in con.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
                    [schema, table]).fetchall()]
                profiles = []
                for col in cols:
                    is_num, distinct = _profile(con, schema, table, col)
                    profiles.append({"column": col, "is_numeric": is_num, "distinct": distinct})
                d1 = _best_dimension(profiles)
                cache[ref] = (d1, _second_dimension(profiles, d1))
            d1, d2 = cache[ref]
            if not d1:
                continue
            con.execute(
                "UPDATE semantic.metric_definition SET dimension = coalesce(dimension, %s), "
                "dimension2 = coalesce(dimension2, %s) WHERE ontology_id = %s AND name = %s",
                [d1, d2, ontology, r["name"]])
            updated += 1
        con.commit()
    return updated
