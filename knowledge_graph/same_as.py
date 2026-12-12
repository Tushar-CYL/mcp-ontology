"""Ontology-scoped same-as links: approve once, honor everywhere.

Cross-source ``entity_links`` stay proposals until approved. This module stores
**approved** same-as decisions for one ontology + thing (e.g. Diana Mercer ≈
Diane Mercer) so KG / Semantic / Context can read one canonical map.

Rules:
* never silent-merge source rows — both keys stay; the map says they are one
* approve is the human gate; propose is reversible
* counting uses ``unique_count`` so metrics/context can avoid double-counting
"""

from __future__ import annotations

import time
from collections import defaultdict

_DDL = """
CREATE TABLE IF NOT EXISTS ontology_same_as (
    ontology_id VARCHAR NOT NULL,
    thing       VARCHAR NOT NULL,
    a_key       VARCHAR NOT NULL,
    b_key       VARCHAR NOT NULL,
    method      VARCHAR,
    confidence  DOUBLE,
    status      VARCHAR NOT NULL DEFAULT 'proposed',
    decided_by  VARCHAR,
    decided_at  TIMESTAMP,
    PRIMARY KEY (ontology_id, thing, a_key, b_key)
)
"""


def _ensure(graph) -> None:
    with graph.lock:
        graph.con.execute(_DDL)


def _norm_pair(a: str, b: str) -> tuple[str, str]:
    a, b = str(a), str(b)
    return (a, b) if a <= b else (b, a)


def propose(
    graph,
    ontology_id: str,
    thing: str,
    a_key: str,
    b_key: str,
    *,
    method: str = "manual",
    confidence: float = 1.0,
) -> dict:
    """Record a proposed same-as (no-op if keys identical)."""
    _ensure(graph)
    if str(a_key) == str(b_key):
        raise ValueError("same-as needs two different keys")
    a, b = _norm_pair(a_key, b_key)
    with graph.lock:
        graph.con.execute(
            "INSERT INTO ontology_same_as("
            "ontology_id, thing, a_key, b_key, method, confidence, status)"
            " VALUES (?,?,?,?,?,?, 'proposed')"
            " ON CONFLICT DO NOTHING",
            [ontology_id, thing, a, b, method, float(confidence)],
        )
    return {"ontology_id": ontology_id, "thing": thing, "a_key": a, "b_key": b,
            "status": "proposed", "method": method, "confidence": confidence}


def decide(
    graph,
    ontology_id: str,
    thing: str,
    a_key: str,
    b_key: str,
    *,
    approve: bool = True,
    decided_by: str = "reviewer",
) -> int:
    """Approve or reject one pair. Approved pairs stick for all layers."""
    _ensure(graph)
    a, b = _norm_pair(a_key, b_key)
    status = "approved" if approve else "rejected"
    with graph.lock:
        cur = graph.con.execute(
            "UPDATE ontology_same_as SET status = ?, decided_by = ?, decided_at = ?"
            " WHERE ontology_id = ? AND thing = ? AND a_key = ? AND b_key = ?",
            [status, decided_by, time.strftime("%Y-%m-%d %H:%M:%S"),
             ontology_id, thing, a, b],
        )
        n = cur.rowcount if cur is not None else 0
        if n:
            return int(n)
        # Allow approve of a pair that was never proposed (manual link).
        if approve:
            graph.con.execute(
                "INSERT INTO ontology_same_as("
                "ontology_id, thing, a_key, b_key, method, confidence, status,"
                " decided_by, decided_at) VALUES (?,?,?,?, 'manual', 1.0, ?, ?, ?)",
                [ontology_id, thing, a, b, status, decided_by,
                 time.strftime("%Y-%m-%d %H:%M:%S")],
            )
            return 1
    return 0


def pairs(graph, ontology_id: str, *, thing: str | None = None,
          status: str | None = "approved") -> list[dict]:
    _ensure(graph)
    sql = ("SELECT ontology_id, thing, a_key, b_key, method, confidence, status,"
           " decided_by, decided_at FROM ontology_same_as WHERE ontology_id = ?")
    args: list = [ontology_id]
    if thing:
        sql += " AND thing = ?"
        args.append(thing)
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY thing, a_key, b_key"
    keys = ("ontology_id", "thing", "a_key", "b_key", "method", "confidence",
            "status", "decided_by", "decided_at")
    return [dict(zip(keys, row)) for row in graph.sql(sql, args)]


def cluster_map(graph, ontology_id: str, thing: str) -> dict[str, str]:
    """Union-find map: every key → canonical key (lexicographically smallest)."""
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb

    for p in pairs(graph, ontology_id, thing=thing, status="approved"):
        union(str(p["a_key"]), str(p["b_key"]))

    return {k: find(k) for k in parent}


def unique_count(keys: list[str] | set[str], cmap: dict[str, str]) -> int:
    """Count identities after applying the same-as map."""
    seen = set()
    for k in keys:
        sk = str(k)
        seen.add(cmap.get(sk, sk))
    return len(seen)


def explain(graph, ontology_id: str, thing: str, key: str) -> dict:
    """What else is approved (or proposed) as the same as this key."""
    cmap = cluster_map(graph, ontology_id, thing)
    canon = cmap.get(str(key), str(key))
    members = sorted(k for k, c in cmap.items() if c == canon) or [str(key)]
    approved = pairs(graph, ontology_id, thing=thing, status="approved")
    proposed = pairs(graph, ontology_id, thing=thing, status="proposed")
    related = [
        p for p in approved + proposed
        if str(key) in (str(p["a_key"]), str(p["b_key"]))
        or str(p["a_key"]) in members
        or str(p["b_key"]) in members
    ]
    return {
        "thing": thing,
        "key": str(key),
        "canonical": canon,
        "members": members,
        "resolved": len(members) > 1,
        "links": related,
    }


def overview_counts(graph, ontology_id: str, thing_counts: dict[str, int]) -> dict[str, dict]:
    """For each thing with approved same-as, report raw vs unique estimate.

    Unique ≈ raw − (sum of (cluster_size − 1) for clusters). Does not scan tables.
    """
    by_thing: dict[str, list[dict]] = defaultdict(list)
    for p in pairs(graph, ontology_id, status="approved"):
        by_thing[p["thing"]].append(p)

    out = {}
    for thing, plist in by_thing.items():
        cmap = cluster_map(graph, ontology_id, thing)
        clusters: dict[str, set[str]] = defaultdict(set)
        for k, c in cmap.items():
            clusters[c].add(k)
        extra = sum(len(m) - 1 for m in clusters.values() if len(m) > 1)
        raw = int(thing_counts.get(thing, 0))
        out[thing] = {
            "raw": raw,
            "clusters": len(clusters),
            "merged_keys": extra,
            "unique_est": max(0, raw - extra) if raw else max(0, len(cmap) - extra),
        }
    return out
