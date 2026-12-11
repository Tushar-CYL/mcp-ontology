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

On industry-scale tables, integrity and identity use capped samples so Validate
never hangs the Knowledge graph page.
"""

from __future__ import annotations

from knowledge_graph.build import qi
from knowledge_graph.explore import _k, model
from ontology import scale


def _edge_integrity(graph, child: dict, parent: dict, link: dict,
                    child_rows: int, parent_rows: int) -> dict:
    cc, pc = qi(link["child_col"]), qi(link["parent_col"])
    sampled = scale.is_huge(child_rows) or scale.is_huge(parent_rows)
    if sampled:
        child_q = scale.sample_ref(child["ref"], link["child_col"])
        parent_q = (f"(SELECT CAST({pc} AS VARCHAR) AS k FROM {parent['ref']} "
                    f"WHERE {pc} IS NOT NULL LIMIT {scale.SAMPLE_ROWS})")
        sample_n, matched_s = graph.sql(f"""
            SELECT count(*),
                   count(*) FILTER (WHERE CAST(k AS VARCHAR) IN (SELECT k FROM {parent_q}))
            FROM {child_q}""")[0]
        sample_n, matched_s = int(sample_n), int(matched_s)
        rate = (matched_s / sample_n) if sample_n else 0.0
        rows = int(child_rows)
        with_value = rows
        matched = int(round(rate * with_value)) if rows else matched_s
        orphans = max(0, with_value - matched)
        example = None
        if orphans and sample_n and matched_s < sample_n:
            hit = graph.sql(f"""
                SELECT CAST(k AS VARCHAR) FROM {child_q}
                WHERE CAST(k AS VARCHAR) NOT IN (SELECT k FROM {parent_q})
                LIMIT 1""")
            example = hit[0][0] if hit else None
    else:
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
        "declared": bool(link.get("declared")),
        "rows": rows, "with_value": with_value, "matched": matched,
        "orphans": orphans,
        "match_pct": round(matched / with_value * 100) if with_value else None,
        "sound": orphans == 0,
        "example_orphan": example,
        "sampled": sampled,
    }


def _identity(graph, s: dict, rows: int) -> dict | None:
    if not s.get("key_cols") or s["key_cols"] == ["__row"]:
        return None
    kexpr = _k(s)
    sampled = scale.is_huge(rows)
    try:
        if sampled:
            # Alias the key expression: DuckDB cannot re-bind CAST(col AS VARCHAR)
            # from an outer SELECT against an unaliased subquery projection.
            sample_n, sample_d = graph.sql(f"""
                SELECT count(k), count(DISTINCT k) FROM (
                    SELECT {kexpr} AS k FROM {s['ref']} WHERE {kexpr} IS NOT NULL
                    LIMIT {scale.SAMPLE_ROWS}) s""")[0]
            sample_n, sample_d = int(sample_n), int(sample_d)
            total = int(rows)
            if sample_n and sample_n != sample_d:
                dup_rate = (sample_n - sample_d) / sample_n
                distinct = int(round(total * (1 - dup_rate)))
                duplicate_rows = total - distinct
                row = graph.sql(f"""
                    SELECT k, count(*) n FROM (
                        SELECT {kexpr} AS k FROM {s['ref']} WHERE {kexpr} IS NOT NULL
                        LIMIT {scale.SAMPLE_ROWS}) s
                    GROUP BY 1 HAVING count(*) > 1 ORDER BY 2 DESC, 1 LIMIT 1""")
                duplicate_keys = max(1, int(round(dup_rate * sample_n))) if row else 0
                example = {"key": row[0][0], "count": int(row[0][1])} if row else None
            else:
                distinct = total
                duplicate_keys = 0
                duplicate_rows = 0
                example = None
        else:
            total, distinct = graph.sql(
                f"SELECT count({kexpr}), count(DISTINCT {kexpr}) FROM {s['ref']}")[0]
            total, distinct = int(total), int(distinct)
            duplicate_keys = 0
            example = None
            duplicate_rows = total - distinct
            if total != distinct:
                row = graph.sql(f"""
                    SELECT {kexpr} AS k, count(*) n FROM {s['ref']}
                    WHERE {kexpr} IS NOT NULL GROUP BY 1 HAVING count(*) > 1
                    ORDER BY 2 DESC, 1 LIMIT 50""")
                duplicate_keys = len(row)
                if row:
                    example = {"key": row[0][0], "count": int(row[0][1])}
    except Exception:                              # noqa: BLE001 - skip unreadable set
        return None
    return {
        "thing": s["thing"], "table": s["member"], "key": s["key"],
        "rows_with_id": total, "distinct_ids": distinct,
        "duplicate_keys": duplicate_keys,
        "duplicate_rows": duplicate_rows,
        "unique": duplicate_keys == 0,
        "example": example,
        "sampled": sampled,
    }


def validate_graph(layer, ontology_id: str, apply_resolutions: bool = True) -> dict:
    """Edge integrity and identity soundness for a built ontology's graph.

    When ``apply_resolutions`` is set, issues a reviewer has already resolved
    (recorded in ``kg_resolution`` via the Solve action) are counted as sound
    rather than re-reported."""
    from ontology import cache
    return cache.remember(
        layer.graph, "kg.validate", ontology_id, (bool(apply_resolutions),),
        lambda: _validate_graph(layer, ontology_id, apply_resolutions),
        ttl=scale.VALIDATE_TTL_S)


def _validate_graph(layer, ontology_id: str, apply_resolutions: bool = True) -> dict:
    g = layer.graph
    m = model(layer, ontology_id)
    rows_of = scale.row_counts(g, m["sets"])

    edges = [_edge_integrity(g, m["sets"][l["child"]], m["sets"][l["parent"]], l,
                             rows_of.get(l["child"], 0), rows_of.get(l["parent"], 0))
             for l in m["links"]]
    identities = [i for i in (
        _identity(g, s, rows_of.get(s["member"], 0)) for s in m["sets"].values()) if i]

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
            approx = "about " if e.get("sampled") else ""
            sample_note = " (estimated on a sample)" if e.get("sampled") else ""
            issues.append({"severity": "warning", "kind": "orphan_edge", "key": e["key"],
                           "text": f"{approx}{e['orphans']:,} {e['from_thing']} records point to a "
                                   f"{e['to_thing']} that does not exist{sample_note}"
                                   + (f" (e.g. {e['example_orphan']})" if e["example_orphan"] else "")})
    for i in identities:
        if not i["unique"] and i["thing"] in done["identities"]:
            i["resolved"] = True
            i["unique"] = True
            continue
        if not i["unique"]:
            approx = "about " if i.get("sampled") else ""
            sample_note = " (estimated on a sample)" if i.get("sampled") else ""
            ex = f" (e.g. {i['example']['key']} x{i['example']['count']})" if i["example"] else ""
            issues.append({"severity": "warning", "kind": "duplicate_identity", "thing": i["thing"],
                           "text": f"{i['thing']}: {approx}{i['duplicate_keys']:,} identifier(s) repeat"
                                   f" across {i['duplicate_rows']:,} extra record(s){sample_note}{ex}"})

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
        "sampled": any(e.get("sampled") for e in edges) or any(i.get("sampled") for i in identities),
        "ok": not issues,
    }
    return {"ontology": ontology_id, "edges": edges, "identities": identities,
            "issues": issues, "summary": summary, "problems": m["problems"]}
