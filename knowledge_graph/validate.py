"""Knowledge-graph validation report (Phase 6 polish).

The knowledge graph is grounded in real records: every edge is a join between
two tables on a key. This report proves that grounding and surfaces the two
ways identity goes wrong:

* **edge integrity** (record level) - for each link, how many child rows
  actually find their parent; an edge with *orphans* points at records that do
  not exist;
* **duplicate identity** - a thing whose identifier repeats (two rows share one
  id: "same thing, or two?");
* **unresolved identity** - the orphan references above, counted as a whole.

A **schema-level** relationship (a declared foreign key) is kept distinct from a
**record-level** one (rows that actually join): each edge reports both its
`declared` flag and its measured match.
"""

from __future__ import annotations

from knowledge_graph.build import qi
from knowledge_graph.explore import _k, model


def _edge_integrity(graph, child: dict, parent: dict, link: dict) -> dict:
    cc, pc = qi(link["child_col"]), qi(link["parent_col"])
    rows, with_value, matched = graph.sql(f"""
        SELECT count(*), count(ch.{cc}),
               count(*) FILTER (WHERE ch.{cc} IS NOT NULL AND CAST(ch.{cc} AS VARCHAR) IN
                   (SELECT CAST({pc} AS VARCHAR) FROM {parent['ref']}))
        FROM {child['ref']} ch""")[0]
    rows, with_value, matched = int(rows), int(with_value), int(matched)
    orphans = with_value - matched
    example = None
    if orphans:
        hit = graph.sql(f"""
            SELECT CAST(ch.{cc} AS VARCHAR) v FROM {child['ref']} ch
            WHERE ch.{cc} IS NOT NULL AND CAST(ch.{cc} AS VARCHAR) NOT IN
                (SELECT CAST({pc} AS VARCHAR) FROM {parent['ref']})
            LIMIT 1""")
        example = hit[0][0] if hit else None
    return {
        "key": link["key"], "label": link["label"],
        "from_thing": link["from_thing"], "to_thing": link["to_thing"],
        "declared": bool(link.get("declared")),          # schema level
        "rows": rows, "with_value": with_value, "matched": matched,   # record level
        "orphans": orphans,
        "match_pct": round(matched / with_value * 100) if with_value else None,
        "sound": orphans == 0,
        "example_orphan": example,
    }


def _identity(graph, s: dict) -> dict | None:
    if not s.get("key_cols") or s["key_cols"] == ["__row"]:
        return None                                   # no business identifier to check
    kexpr = _k(s)
    total, distinct = graph.sql(
        f"SELECT count({kexpr}), count(DISTINCT {kexpr}) FROM {s['ref']}")[0]
    total, distinct = int(total), int(distinct)
    duplicate_keys = 0
    example = None
    if total != distinct:
        row = graph.sql(f"""
            SELECT {kexpr} k, count(*) n FROM {s['ref']}
            WHERE {kexpr} IS NOT NULL GROUP BY 1 HAVING count(*) > 1
            ORDER BY 2 DESC, 1""")
        duplicate_keys = len(row)
        if row:
            example = {"key": row[0][0], "count": int(row[0][1])}
    return {
        "thing": s["thing"], "table": s["member"], "key": s["key"],
        "rows_with_id": total, "distinct_ids": distinct,
        "duplicate_keys": duplicate_keys,
        "duplicate_rows": total - distinct,           # extra rows beyond unique ids
        "unique": duplicate_keys == 0,
        "example": example,
    }


def validate_graph(layer, ontology_id: str, apply_resolutions: bool = True) -> dict:
    """Edge integrity and identity soundness for a built ontology's graph.

    When ``apply_resolutions`` is set, issues a reviewer has already resolved
    (recorded in ``kg_resolution`` via the Solve action) are counted as sound
    rather than re-reported."""
    g = layer.graph
    m = model(layer, ontology_id)

    edges = [_edge_integrity(g, m["sets"][l["child"]], m["sets"][l["parent"]], l)
             for l in m["links"]]
    identities = [i for i in (_identity(g, s) for s in m["sets"].values()) if i]

    done = {"edges": set(), "identities": set()}
    if apply_resolutions:
        try:
            from knowledge_graph.kg_resolve import resolved
            done = resolved(g, ontology_id)
        except Exception:  # noqa: BLE001 - resolution overlay is optional
            pass

    issues: list[dict] = []
    resolved_refs = 0
    for e in edges:
        if e["orphans"] and e["key"] in done["edges"]:
            e["resolved"] = True
            e["sound"] = True
            resolved_refs += e["orphans"]
            continue
        if e["orphans"]:
            issues.append({"severity": "warning", "kind": "orphan_edge", "key": e["key"],
                           "text": f"{e['orphans']:,} {e['from_thing']} records point to a "
                                   f"{e['to_thing']} that does not exist"
                                   + (f" (e.g. {e['example_orphan']})" if e["example_orphan"] else "")})
    for i in identities:
        if not i["unique"] and i["thing"] in done["identities"]:
            i["resolved"] = True
            i["unique"] = True
            continue
        if not i["unique"]:
            ex = f" (e.g. {i['example']['key']} x{i['example']['count']})" if i["example"] else ""
            issues.append({"severity": "warning", "kind": "duplicate_identity", "thing": i["thing"],
                           "text": f"{i['thing']}: {i['duplicate_keys']:,} identifier(s) repeat"
                                   f" across {i['duplicate_rows']:,} extra record(s){ex}"})

    unresolved = sum(e["orphans"] for e in edges if not e.get("resolved"))
    summary = {
        "edges": len(edges),
        "edges_sound": sum(1 for e in edges if e["sound"]),
        "edges_with_orphans": sum(1 for e in edges if e["orphans"] and not e.get("resolved")),
        "unresolved_references": unresolved,
        "resolved_references": resolved_refs,
        "identities_checked": len(identities),
        "identities_unique": sum(1 for i in identities if i["unique"]),
        "identities_with_duplicates": sum(1 for i in identities if not i["unique"]),
        "ok": not issues,
    }
    return {"ontology": ontology_id, "edges": edges, "identities": identities,
            "issues": issues, "summary": summary, "problems": m["problems"]}
