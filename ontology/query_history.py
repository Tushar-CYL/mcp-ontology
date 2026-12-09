"""Mine query history (SQL logs) as ontology build input.

Accept uploaded history files (``.sql`` / ``.txt`` / ``.log`` / ``.json``) and
extract:

* join pairs ``(left_table, left_col, right_table, right_col)``
* aggregate measure candidates ``SUM/COUNT/AVG(...)``

Hints are stored on the ontology and applied after the data draft to boost
data-proved links and seed draft SQL attributes under matching terms.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ontology import registry as reg

KIND_KEY = "query_history:hints"
_JOIN = re.compile(
    r"\bjoin\s+([a-zA-Z_][\w.]*)(?:\s+(?:as\s+)?(?!on\b)(\w+))?\s+on\s+"
    r"([a-zA-Z_][\w.]*)\s*=\s*([a-zA-Z_][\w.]*)",
    re.I,
)
_FROM = re.compile(r"\bfrom\s+([a-zA-Z_][\w.]*)", re.I)
_AGG = re.compile(
    r"\b(sum|count|avg|min|max)\s*\(\s*([a-zA-Z_][\w.]*)\s*\)",
    re.I,
)


def read_files(paths: list[str]) -> str:
    chunks: list[str] = []
    for raw in paths or []:
        p = Path(str(raw).strip().strip('"'))
        if not p.exists() or not p.is_file():
            continue
        if p.suffix.lower() not in {".sql", ".txt", ".log", ".json", ".csv", ".md", ""}:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if p.suffix.lower() == ".json":
            try:
                data = json.loads(text)
                if isinstance(data, list):
                    text = "\n".join(
                        str(x.get("query") or x.get("sql") or x) for x in data)
                elif isinstance(data, dict):
                    text = str(data.get("query") or data.get("sql") or text)
            except json.JSONDecodeError:
                pass
        if text.strip():
            chunks.append(text)
    return "\n\n".join(chunks)


def parse(text: str) -> dict:
    """Return ``{joins: [...], measures: [...], statements: n}``."""
    joins: list[dict] = []
    measures: list[dict] = []
    seen_j: set[tuple] = set()
    seen_m: set[tuple] = set()
    # Split on semicolons / blank lines into rough statements
    parts = re.split(r";|\n\s*\n", text or "")
    n = 0
    for part in parts:
        sql = part.strip()
        if not sql or not re.search(r"\bselect\b|\bwith\b", sql, re.I):
            continue
        n += 1
        for m in _JOIN.finditer(sql):
            right_table = m.group(1)
            left_ref, right_ref = m.group(3), m.group(4)
            lt, lc = _split_ref(left_ref)
            rt, rc = _split_ref(right_ref)
            if not rt:
                rt = right_table
            key = (lt, lc, rt, rc)
            if key in seen_j or not lc or not rc:
                continue
            seen_j.add(key)
            joins.append({
                "left_table": lt, "left_column": lc,
                "right_table": rt, "right_column": rc,
            })
        # Bare FROM tables help measure binding
        froms = [m.group(1) for m in _FROM.finditer(sql)]
        for am in _AGG.finditer(sql):
            fn, col = am.group(1).upper(), am.group(2)
            table, column = _split_ref(col)
            if not table and froms:
                table = froms[0].split(".")[-1]
            mk = (fn, table, column)
            if mk in seen_m or not column:
                continue
            seen_m.add(mk)
            measures.append({
                "fn": fn, "table": table or "", "column": column,
                "expression": f"SELECT {fn}({col}) AS value"
                + (f" FROM {table}" if table else ""),
                "name": f"{fn.title()} {column.replace('_', ' ')}",
            })
    return {"joins": joins, "measures": measures, "statements": n}


def _split_ref(ref: str) -> tuple[str, str]:
    parts = [p for p in (ref or "").split(".") if p]
    if len(parts) >= 2:
        return parts[-2], parts[-1]
    if len(parts) == 1:
        return "", parts[0]
    return "", ""


def store(graph, ontology_id: str, *, text: str = "", paths: list[str] | None = None,
          by: str = "you") -> dict:
    file_text = read_files(list(paths or []))
    combined = "\n\n".join(x for x in (text or "", file_text) if x.strip())
    hints = parse(combined)
    reg.put(graph, ontology_id, "meaning", KIND_KEY, {
        "text": (text or "")[:50_000],
        "paths": list(paths or []),
        "hints": hints,
        "by": by,
    }, fact=True)
    return {"statements": hints["statements"], "joins": len(hints["joins"]),
            "measures": len(hints["measures"])}


def load(graph, ontology_id: str) -> dict:
    item = reg.get_item(graph, ontology_id, "meaning", KIND_KEY, missing_ok=True)
    if not item:
        return {"joins": [], "measures": [], "statements": 0}
    return dict((item.get("payload") or {}).get("hints") or {})


def apply_to_build(layer, ontology_id: str, *, progress=None) -> dict:
    """Boost relationships from mined joins; seed draft SQL attrs from aggregates."""
    say = progress or (lambda _l: None)
    from ontology import term_attrs as ta
    from ontology import simple

    graph = layer.graph
    hints = load(graph, ontology_id)
    joins = hints.get("joins") or []
    measures = hints.get("measures") or []
    if not joins and not measures:
        return {"joins_applied": 0, "measures_seeded": 0}

    view = simple.view(graph, ontology_id)
    # Map short table name → thing
    table_thing: dict[str, dict] = {}
    for th in view["things"]:
        for t in th.get("tables") or []:
            short = t.split(".")[-1].lower()
            table_thing[short] = th
            table_thing[t.lower()] = th

    applied = 0
    for j in joins:
        lt, rt = (j.get("left_table") or "").lower(), (j.get("right_table") or "").lower()
        a, b = table_thing.get(lt), table_thing.get(rt)
        if not a or not b or a["key"] == b["key"]:
            continue
        lc, rc = j.get("left_column"), j.get("right_column")
        # Find existing relationship or create a draft with query-history provenance
        key = f"{a['key']}->{b['key']}"
        existing = reg.get_item(graph, ontology_id, "relationship", key, missing_ok=True)
        if existing:
            payload = dict(existing["payload"] or {})
            evidence = list(existing.get("evidence") or [])
            if "query_history" not in " ".join(evidence):
                evidence = ([f"query_history join {lt}.{lc} = {rt}.{rc}"] + evidence)[:5]
                # Nudge match upward when history confirms
                matched = float(payload.get("matched") or 0)
                payload["matched"] = max(matched, 0.96)
                payload["check"] = "verified"
                payload["declared"] = payload.get("declared") or "query_history"
                reg.put(graph, ontology_id, "relationship", key, payload, fact=True,
                        confidence=0.95, evidence=evidence)
                applied += 1
        else:
            from_col = f"{lt}.{lc}" if lt else lc
            to_col = f"{rt}.{rc}" if rt else rc
            reg.put(graph, ontology_id, "relationship", key, {
                "from_concept": a["key"], "to_concept": b["key"],
                "from": from_col, "to": to_col,
                "cardinality": "many-to-one",
                "matched": 0.9,
                "check": "verified",
                "declared": "query_history",
                "verb": None,
            }, fact=True, confidence=0.9,
                evidence=[f"query_history join {from_col} = {to_col}"])
            applied += 1

    seeded = 0
    for m in measures:
        table = (m.get("table") or "").lower()
        th = table_thing.get(table)
        if not th:
            continue
        name = m.get("name") or "Measure"
        # Don't overwrite certified attrs
        attr_key = ta._attr_key(th["key"], name)
        existing = reg.get_item(graph, ontology_id, "meaning", attr_key, missing_ok=True)
        if existing and (existing.get("payload") or {}).get("status") == "certified":
            continue
        expr = m.get("expression") or ""
        if not expr:
            continue
        try:
            ta.upsert_sql_attr(layer, ontology_id, concept=th["key"], name=name,
                               expression=expr,
                               description="Proposed from query history",
                               by="query_history", certify=False)
            seeded += 1
        except Exception:  # noqa: BLE001 — history proposals must not fail the build
            continue

    say(f"Query history: {applied} joins applied, {seeded} SQL measures proposed")
    return {"joins_applied": applied, "measures_seeded": seeded}
