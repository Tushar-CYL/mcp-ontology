"""Static SQL checks. Only read-only selects against semantic views pass."""

from __future__ import annotations

import re

DENY_FUNCS = {"pg_read_file", "dblink", "lo_import", "lo_export", "copy"}
_IDENT = re.compile(r"(^|[^a-z])(id|_id)$", re.I)


def _name(table) -> str:
    schema = getattr(table, "db", None) or ""
    name = getattr(table, "name", None) or ""
    full = f"{schema}.{name}" if schema else str(name)
    return full.replace('"', "").lower()


def validate_sql(sql: str) -> tuple[bool, str]:
    text = (sql or "").strip().rstrip(";")
    if not text:
        return False, "empty SQL"
    try:
        import sqlglot
        from sqlglot import exp
        tree = sqlglot.parse_one(text, read="postgres")
    except Exception as exc:  # noqa: BLE001
        return False, f"SQL parse failed: {exc}"
    banned = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command)
    for kind in banned:
        if isinstance(tree, kind):
            return False, f"{kind.__name__} is not allowed"
    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):
            return False, "SELECT * is not allowed"
    for func in tree.find_all(exp.Anonymous, exp.Func):
        fname = (getattr(func, "name", None) or getattr(getattr(func, "this", None), "name", "") or "")
        if str(fname).lower() in DENY_FUNCS:
            return False, f"function {fname} is not allowed"
    tables = list(tree.find_all(exp.Table))
    if not tables:
        return False, "query must read a semantic view"
    for table in tables:
        name = _name(table)
        # Allowed: the curated semantic views and any loaded source schema
        # (src_*). Both are read-only to the query role; raw base tables are not.
        if not (name.startswith("semantic.v_") or name.startswith("src_")):
            return False, f"table {name or '?'} is outside the read-only allowlist"
    joins = list(tree.find_all(exp.Join))
    for join in joins:
        if join.args.get("on") is None and "cross" in str(join.args.get("side") or "").lower():
            return False, "cross joins without a predicate are not allowed"
    for agg in tree.find_all(exp.AggFunc):
        for col in agg.find_all(exp.Column):
            if _IDENT.search(col.name or ""):
                return False, f"aggregation over identifier {col.name} is not allowed"
    return True, "ok"
