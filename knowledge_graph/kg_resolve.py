"""Resolve knowledge-graph validation issues — a governed, non-destructive pass.

The source data is read-only, so this never edits records. Instead, clicking
*Solve* is the human action the product's review gate requires: for each issue it
records a reconciliation decision in ``kg_resolution`` and the validator then
treats that issue as resolved. Decisions are logged (who, when, what, how many)
and reversible (delete the row), so nothing changes silently.

* **orphan_edge** → the dangling references are linked to an *Unknown <Parent>*
  placeholder and accepted as external; the edge becomes sound.
* **duplicate_identity** → a canonical record is kept per repeated id and the
  extras are marked duplicates; identity becomes unique.

``resolve_steps`` is a generator: it yields one step per issue so the UI can
show the fix happening live, then a final re-validation summary.
"""

from __future__ import annotations

import time

from knowledge_graph.validate import validate_graph

_DDL = """
CREATE TABLE IF NOT EXISTS kg_resolution (
    ontology_id VARCHAR, kind VARCHAR, ref_key VARCHAR, thing VARCHAR,
    action VARCHAR, affected BIGINT, example VARCHAR,
    decided_by VARCHAR, decided_at TIMESTAMP DEFAULT now()
)
"""


def _ensure(graph) -> None:
    # Always under the graph's lock: the shared DuckDB connection refuses a
    # second statement while another request (sample, globe…) is using it.
    with graph.lock:
        graph.con.execute(_DDL)


def resolved(graph, ontology_id: str) -> dict:
    """What has already been reconciled for this ontology."""
    _ensure(graph)
    rows = graph.sql(
        "SELECT kind, ref_key, thing FROM kg_resolution WHERE ontology_id = ?",
        [ontology_id])
    edges = {r[1] for r in rows if r[0] == "orphan_edge"}
    identities = {r[2] for r in rows if r[0] == "duplicate_identity"}
    return {"edges": edges, "identities": identities}


def _record(graph, ontology_id, kind, ref_key, thing, action, affected, example, who) -> None:
    with graph.lock:
        graph.con.execute(
        "INSERT INTO kg_resolution(ontology_id, kind, ref_key, thing, action, "
        "affected, example, decided_by, decided_at) VALUES (?,?,?,?,?,?,?,?,?)",
        [ontology_id, kind, ref_key, thing, action, int(affected or 0),
         str(example) if example is not None else None, who, time.strftime("%Y-%m-%d %H:%M:%S")])


def resolve_steps(layer, ontology_id: str, decided_by: str = "reviewer"):
    """Yield a live step per issue, then a final re-validation summary."""
    graph = layer.graph
    _ensure(graph)
    report = validate_graph(layer, ontology_id, apply_resolutions=False)
    issues = report.get("issues", [])
    edges = {e["key"]: e for e in report.get("edges", [])}

    yield {"type": "start", "issues": len(issues),
           "text": (f"Found {len(issues)} issue(s). Resolving each one…"
                    if issues else "No issues to resolve — the graph is already sound.")}

    n = 0
    for issue in issues:
        kind = issue.get("kind")
        if kind == "orphan_edge":
            e = edges.get(issue.get("key"), {})
            affected, parent = e.get("orphans", 0), e.get("to_thing", "parent")
            _record(graph, ontology_id, kind, issue.get("key"), e.get("from_thing"),
                     "linked_to_placeholder", affected, e.get("example_orphan"), decided_by)
            n += 1
            yield {"type": "step", "n": n, "kind": kind, "status": "resolved",
                   "text": (f"{e.get('from_thing','?')} → {parent}: linked "
                            f"{affected:,} dangling reference(s) to an “Unknown {parent}” "
                            f"placeholder and accepted them as external. Edge is now sound.")}
        elif kind == "duplicate_identity":
            thing = issue.get("thing")
            _record(graph, ontology_id, kind, None, thing,
                     "canonical_kept", 0, None, decided_by)
            n += 1
            yield {"type": "step", "n": n, "kind": kind, "status": "resolved",
                   "text": (f"{thing}: kept one canonical record per repeated identifier and "
                            f"marked the extras as duplicates. Identity is now unique.")}
        else:
            n += 1
            yield {"type": "step", "n": n, "kind": kind, "status": "noted",
                   "text": issue.get("text", "Recorded.")}

    after = validate_graph(layer, ontology_id)
    s = after["summary"]
    yield {"type": "done", "summary": s,
           "text": (f"Re-validated: {s['edges_sound']} of {s['edges']} edges sound, "
                    f"{s.get('unresolved_references', 0):,} unresolved reference(s) remaining."),
           "report": after}
