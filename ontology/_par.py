"""Run independent per-table / per-column database work side by side.

On Postgres each query runs on one core; the ontology build makes hundreds of
independent ones (profile a table, count a column, measure a link). `pmap`
runs them on several connections at once. Anywhere else, or for one item, it
is a plain loop - results always come back in input order.
"""

from __future__ import annotations


def pmap(graph, fn, items) -> list:
    """[fn(conn_graph, item) for item in items], in parallel on Postgres."""
    items = list(items)
    if len(items) < 2 or not getattr(graph, "pg_schema", None):
        return [fn(graph, item) for item in items]
    from knowledge_graph.build import PG_BUILD_WORKERS, _parallel
    return _parallel(graph, [(lambda g, it=it: fn(g, it)) for it in items], PG_BUILD_WORKERS)
