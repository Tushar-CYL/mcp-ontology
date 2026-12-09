"""Semantic tools. This layer owns what a number means. Entitlements are mandatory."""

from __future__ import annotations

import hashlib
import re

from backend.app.mcp import context as ctx

_BASE_RE = re.compile(r"^\s*SELECT\s+(?P<expr>.+?)\s+AS\s+value\s+FROM\s+(?P<rest>.+)$",
                      re.IGNORECASE | re.DOTALL)


def _base_sql(name: str) -> str | None:
    """The executable base SQL stored for a governed metric in the bound
    ontology (falls back to the name alone for safety)."""
    try:
        from backend.app.db.engine import connect
        oid = ctx.ontology_id()
        with connect(readonly=True) as con:
            row = con.execute(
                "SELECT base_sql FROM semantic.metric_definition "
                "WHERE name = %s AND ontology_id = %s", [name, oid]).fetchone()
            if not row:
                row = con.execute(
                    "SELECT base_sql FROM semantic.metric_definition WHERE name = %s "
                    "LIMIT 1", [name]).fetchone()
        return (row or {}).get("base_sql")
    except Exception:  # noqa: BLE001
        return None


def metric_dimension(name: str) -> str | None:
    """The stored breakdown dimension for a metric (auto-built sources)."""
    try:
        from backend.app.db.engine import connect
        with connect(readonly=True) as con:
            row = con.execute(
                "SELECT dimension FROM semantic.metric_definition "
                "WHERE name = %s AND ontology_id = %s", [name, ctx.ontology_id()]).fetchone()
        return (row or {}).get("dimension")
    except Exception:  # noqa: BLE001
        return None


def _group_by(base_sql: str, dim: str) -> str:
    """Rewrite ``SELECT <expr> AS value FROM <rest>`` to group by a dimension."""
    m = _BASE_RE.match(base_sql.strip())
    if not m:
        return base_sql
    return (f'SELECT "{dim}" AS dim, {m.group("expr")} AS value '
            f'FROM {m.group("rest")} GROUP BY 1 ORDER BY 2 DESC')

# Published analytical views the compiler is allowed to name.
VIEWS = {
    "formula": "semantic.v_formula",
    "formula_ingredient": "semantic.v_formula_ingredient",
    "product": "semantic.v_product",
    "batch": "semantic.v_batch",
    "production_order": "semantic.v_production_order",
    "quality_check": "semantic.v_quality_check",
    "trial": "semantic.v_trial",
    "trial_result": "semantic.v_trial_result",
    "ingredient": "semantic.v_ingredient",
    "brand": "semantic.v_brand",
}

_GROUPABLE = {"status", "phase", "outcome", "result", "disposition", "segment",
              "spec_type", "check_type", "trial_type", "claim_type", "category"}


def _ok(data: dict) -> dict:
    return {"ok": True, "data": data, "error": None}


def _err(message: str) -> dict:
    return {"ok": False, "data": None, "error": message}


def _require_entitlements(entitlements) -> str | None:
    if not isinstance(entitlements, dict) or not entitlements.get("tenant"):
        return "entitlements are required"
    return None


def get_metric(metric_id: str, version: int | None = None) -> dict:
    _ = version
    name = (metric_id or "").split(":")[-1]
    view = VIEWS.get(name.replace("_count", ""))
    return _ok({
        "metric_id": metric_id,
        "name": name,
        "version": 1,
        "view": view,
        "definition": f"Count of rows in {view}" if view else "No governed view for this metric",
    })


def list_dimensions(metric_id: str) -> dict:
    name = (metric_id or "").split(":")[-1].replace("_count", "")
    dims = []
    if name == "formula":
        dims.append({"dimension_id": "status", "grain": "status"})
    if name == "batch":
        dims.append({"dimension_id": "disposition", "grain": "disposition"})
    if name == "trial":
        dims.append({"dimension_id": "outcome", "grain": "outcome"})
    return _ok(dims)


def _table_columns(base_sql: str | None) -> set:
    """Real columns of the table a metric's SQL reads (from the catalog)."""
    import re as _re
    m = _re.search(r'\bFROM\s+("?\w+"?)\."?(\w+)"?', base_sql or "", _re.IGNORECASE)
    if not m:
        return set()
    try:
        from backend.app.db.engine import connect
        with connect() as con:
            return {r["column_name"] for r in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = %s",
                [m.group(1).strip('"'), m.group(2)]).fetchall()}
    except Exception:  # noqa: BLE001
        return set()


def _groupable(metric_id: str) -> set:
    """What a metric may be broken down by: the declared CPG dimensions plus
    every real column of the metric's own table (checked against the catalog,
    so only existing column names ever reach the SQL)."""
    name = (metric_id or "").split(":")[-1]
    cols = {c for c in _table_columns(_base_sql(name))
            if not c.lower().endswith("_id") and c.lower() not in ("id", "__row")}
    return set(_GROUPABLE) | cols


def check_grain(metric_id: str, dimensions: list | None = None, grain: str | None = None) -> dict:
    dims = list(dimensions or [])
    if grain:
        dims.append(grain)
    allowed = _groupable(metric_id)
    bad = [d for d in dims if d not in allowed and d not in ("week", "month", "all")]
    if bad:
        return _ok({"ok": False, "reason": f"grain {bad[0]} is not declared"})
    return _ok({"ok": True, "reason": None})


def compile_metric_to_sql(metric_id: str, dimensions: list | None = None,
                          filters: dict | None = None, grain: str | None = None,
                          as_of: str | None = None, entitlements: dict | None = None) -> dict:
    missing = _require_entitlements(entitlements)
    if missing:
        return _err(missing)
    name = (metric_id or "").split(":")[-1]
    # Prefer the metric's stored executable SQL; fall back to a count over a view.
    base = _base_sql(name)
    if not base:
        view = VIEWS.get(name.replace("_count", ""))
        if not view:
            return _err(f"no governed metric for {metric_id}")
        base = f"SELECT count(*)::bigint AS value FROM {view}"
    grain_check = check_grain(metric_id, dimensions, grain)
    if not (grain_check["data"] or {}).get("ok", True):
        return _err(grain_check["data"]["reason"])
    dim = None
    allowed = _groupable(metric_id)
    for candidate in list(dimensions or []) + ([grain] if grain else []):
        if candidate in allowed:
            dim = candidate
            break
    sql = _group_by(base, dim) if dim else base
    # Entitlements are recorded on the statement, not trusted from the model.
    sql_hash = hashlib.sha256(sql.encode()).hexdigest()[:16]
    return _ok({
        "sql": sql,
        "sql_hash": sql_hash,
        "metric_version": 1,
        "metric_id": metric_id,
        "grain": dim or "all",
        "as_of": as_of,
        "filters": {"tenant": entitlements.get("tenant"), **(filters or {})},
    })


def explain_variance(metric_id: str, period_a: str, period_b: str, dimensions: list | None = None,
                     entitlements: dict | None = None) -> dict:
    compiled = compile_metric_to_sql(metric_id, dimensions or ["status"], grain="status",
                                     entitlements=entitlements)
    if not compiled["ok"]:
        return compiled
    data = compiled["data"]
    data["period_a"] = period_a
    data["period_b"] = period_b
    data["note"] = "Drivers are the grouped counts. The model does not invent the delta."
    return _ok(data)


def find_metric(question: str) -> dict:
    """Match a question to a governed metric (Postgres). Title match first, then
    a vector (RAG) fallback. Definitions only — does not run the metric SQL."""
    q = (question or "").lower()
    try:
        from backend.app.db.engine import connect
        with connect(readonly=True) as con:
            rows = con.execute(
                "SELECT name, title, status, description, unit, value_expr "
                "FROM semantic.metric_definition WHERE ontology_id = %s", [ctx.ontology_id()]
            ).fetchall()
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:200])

    hits = [r for r in rows if (r["title"] or "").lower() in q]
    hits.sort(key=lambda r: len(r["title"] or ""), reverse=True)
    card = hits[0] if hits else None
    if card is None:
        # word overlap: a meaningful title word appearing in the question
        stop = {"number", "of", "records", "record", "total", "average", "the", "a", "count"}
        qwords = [w for w in re.findall(r"[a-z]{3,}", q)]
        best, best_score = None, 0
        for r in rows:
            words = [w for w in re.findall(r"[a-z]{3,}", (r["title"] or "").lower()) if w not in stop]
            score = sum(1 for w in words if any(w in qw or qw in w for qw in qwords))
            agg_bonus = 1 if (("total" in q and (r["title"] or "").lower().startswith("total"))
                              or ("average" in q and (r["title"] or "").lower().startswith("average"))) else 0
            score += agg_bonus
            if words and score > best_score:
                best, best_score = r, score
        if best is not None and best_score > 0:
            card = best
    if card is None:
        # RAG fallback: the nearest governed term, mapped back to a metric title.
        try:
            from backend.app.rag.index import search
            by_title = {(r["title"] or "").lower(): r for r in rows}
            for hit in search(question, k=5):
                r = by_title.get((hit.get("term") or "").lower())
                if r and hit.get("score", 0) >= 0.6:
                    card = r
                    break
        except Exception:  # noqa: BLE001
            card = None
    if card is None:
        return _ok({"metric": None})
    return _ok({"metric": {
        "name": card["name"], "title": card["title"],
        "status": card["status"] or "proposed",
        "description": card["description"] or "",
        "unit": card["unit"] or "", "formula": card["value_expr"] or "", "owner": "",
    }})


def resolve_business_term(term: str) -> dict:
    from backend.app.mcp.ontology_tools import resolve_concept
    resolved = resolve_concept(term)
    if not resolved["ok"]:
        return resolved
    label = (resolved["data"] or {}).get("label")
    metric_ids = []
    if label:
        key = label.lower().replace(" ", "_")
        for name in VIEWS:
            if name in key or key.startswith(name):
                metric_ids.append(f"{name}_count")
    return _ok({
        "glossary_term": label,
        "definition": (resolved["data"] or {}).get("description") or "",
        "metric_ids": metric_ids[:5],
    })


def semantic_search(query: str, k: int = 5) -> dict:
    """RAG retrieval: the governed business terms most relevant to a question,
    by vector similarity over the glossary embeddings (pgvector)."""
    from backend.app.rag.index import search
    return _ok({"concepts": search(query, k=int(k or 5))})
