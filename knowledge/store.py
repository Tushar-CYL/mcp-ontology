"""The governed knowledge store: reusable Domain and Process knowledge.

The manager's three ontology layers are:

* **Data** - built dynamically from the connected data (``ontology/simple.py``);
* **Process** - reusable business *activities* and their flow;
* **Domain** - reusable business *concepts* and their meanings.

Process and Domain are **embedded** platform knowledge that a team can also
extend and correct. Unlike the Data layer they are not tied to one customer's
tables, so they live here in their own governed store, keyed by a repository
name (an industry subdomain such as ``cpg_personal_care``), shared across every
ontology built for that subdomain.

Every item - a Domain concept or a Process activity - is stored the same way: a
JSON payload plus the governance fields the build plan calls for, kept as
*separate columns* so they can be queried and reasoned about, not buried in the
payload:

* ``ontology_layer``   - DOMAIN or PROCESS;
* ``provenance``       - one or more sources (a list), because a concept can be
                         known to the standard *and* confirmed by a customer *and*
                         present in the data at the same time;
* ``approval_status``  - Draft -> In Review -> Approved -> Published;
* ``version``          - bumped on every change;
* ``confidence``       - 0..1;
* ``created_by`` / ``updated_by`` - identity;
* ``relationships``    - typed, directional, with a confidence (not just a
                         cardinality): ``{predicate, target, direction, confidence}``.

The platform ships the embedded knowledge as JSON seeds (``knowledge/data``).
``seed`` loads a seed once; it never overwrites an item a team has already
edited, so platform updates and local edits coexist. Conflicts are resolved by a
person, never silently: an Approved item is not replaced by a re-seed.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

# -- the governance vocabulary ------------------------------------------------ #
LAYERS = ("DATA", "PROCESS", "DOMAIN")

# Provenance: where a piece of knowledge came from. A concept may carry several.
PROVENANCE = ("PLATFORM_REFERENCE", "CUSTOMER_PROVIDED", "TECHNICAL_SCHEMA",
              "AI_INFERRED", "HUMAN_CURATED")

# The review lifecycle. Drafts and reviews are proposals; only Approved and
# Published are trusted. Published is a frozen, numbered release.
STATUSES = ("Draft", "In Review", "Approved", "Published")
_TRUSTED = ("Approved", "Published")

# Allowed status transitions (a small, explicit state machine).
_TRANSITIONS = {
    "Draft": {"In Review", "Approved"},          # allow a fast path for curators
    "In Review": {"Approved", "Draft"},          # approve, or send back
    "Approved": {"Published", "In Review"},       # publish, or re-open for change
    "Published": {"In Review"},                   # re-open a published item to revise
}

# Relationship directions, so a link reads the right way round.
DIRECTIONS = ("outgoing", "incoming", "undirected")

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS k_items ("
    " repo TEXT, layer TEXT, cid TEXT,"
    " payload TEXT, provenance TEXT, relationships TEXT,"
    " approval_status TEXT, version INTEGER, confidence DOUBLE,"
    " owner TEXT, created_by TEXT, updated_by TEXT,"
    " created_at TEXT, updated_at TEXT,"
    " PRIMARY KEY (repo, layer, cid))",
    "CREATE TABLE IF NOT EXISTS k_audit ("
    " repo TEXT, layer TEXT, cid TEXT, action TEXT, by_user TEXT,"
    " note TEXT, at_ts TEXT, seq BIGINT)",
    "CREATE TABLE IF NOT EXISTS k_seeded (repo TEXT, layer TEXT, name TEXT,"
    " version INTEGER, at_ts TEXT, PRIMARY KEY (repo, layer))",
    "CREATE TABLE IF NOT EXISTS k_versions (repo TEXT, version INTEGER,"
    " published_at TEXT, by_user TEXT, notes TEXT, snapshot TEXT,"
    " PRIMARY KEY (repo, version))",
)


class KnowledgeError(ValueError):
    """A rejected write: unknown layer/status, a bad transition, a missing id."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def _key(text: str) -> str:
    """A loose match key: normalised, naive-singular per word."""
    words = _norm(text).split()
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


def ensure(graph) -> None:
    """Create the store's tables once per open database."""
    if getattr(graph, "_knowledge_ready", False):
        return
    with graph.lock:
        for statement in _SCHEMA:
            graph.con.execute(statement)
    graph._knowledge_ready = True


# -- validation --------------------------------------------------------------- #
def _check_layer(layer: str) -> str:
    if layer not in LAYERS:
        raise KnowledgeError(f"layer must be one of {', '.join(LAYERS)}; got {layer!r}")
    return layer


def _check_status(status: str) -> str:
    if status not in STATUSES:
        raise KnowledgeError(f"status must be one of {', '.join(STATUSES)}; got {status!r}")
    return status


def _clean_provenance(provenance) -> list[str]:
    """A de-duplicated list of known provenance tags, order preserved."""
    out: list[str] = []
    for p in (provenance or []):
        p = str(p).strip().upper()
        if p and p not in PROVENANCE:
            raise KnowledgeError(f"unknown provenance {p!r}; use {', '.join(PROVENANCE)}")
        if p and p not in out:
            out.append(p)
    return out


def _clean_relationships(relationships) -> list[dict]:
    """Typed, directional relationships with a confidence. Each needs a
    predicate and a target; direction defaults to outgoing, confidence to 1.0."""
    out: list[dict] = []
    for rel in (relationships or []):
        predicate = str(rel.get("predicate") or "").strip()
        target = str(rel.get("target") or "").strip()
        if not predicate or not target:
            raise KnowledgeError(f"a relationship needs a predicate and a target; got {rel!r}")
        direction = rel.get("direction", "outgoing")
        if direction not in DIRECTIONS:
            raise KnowledgeError(f"direction must be one of {', '.join(DIRECTIONS)}; got {direction!r}")
        try:
            confidence = float(rel.get("confidence", 1.0))
        except (TypeError, ValueError):
            raise KnowledgeError(f"relationship confidence must be a number; got {rel.get('confidence')!r}")
        out.append({"predicate": predicate, "target": target,
                    "direction": direction, "confidence": max(0.0, min(1.0, confidence))})
    return out


def _row(row) -> dict:
    (repo, layer, cid, payload, provenance, relationships, status, version,
     confidence, owner, created_by, updated_by, created_at, updated_at) = row
    return {
        "repo": repo, "ontology_layer": layer, "id": cid,
        "payload": json.loads(payload or "{}"),
        "provenance": json.loads(provenance or "[]"),
        "relationships": json.loads(relationships or "[]"),
        "approval_status": status, "version": int(version or 1),
        "confidence": confidence, "owner": owner or "",
        "created_by": created_by or "", "updated_by": updated_by or "",
        "created_at": created_at, "updated_at": updated_at,
    }


def _audit(graph, repo, layer, cid, action, by, note) -> None:
    with graph.lock:
        seq = graph.con.execute("SELECT coalesce(max(seq), 0) + 1 FROM k_audit").fetchone()[0]
        graph.con.execute("INSERT INTO k_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          [repo, layer, cid, action, by, note, _now(), seq])


# -- writes ------------------------------------------------------------------- #
def put(graph, repo: str, layer: str, cid: str, *, payload: dict,
        provenance=None, relationships=None, status: str = "Draft",
        confidence: float = 1.0, owner: str = "", by: str = "platform") -> dict:
    """Create or replace an item. Bumps the version and records who did it.

    This is the low-level write; ``create`` and ``update`` are the friendly
    entry points. Re-seeding uses this but must not clobber a team's edit, so it
    goes through ``seed`` which checks first.
    """
    ensure(graph)
    layer = _check_layer(layer)
    status = _check_status(status)
    cid = str(cid or "").strip()
    if not cid:
        raise KnowledgeError("an item needs an id")
    prov = _clean_provenance(provenance)
    rels = _clean_relationships(relationships)
    current = get(graph, repo, layer, cid)
    now = _now()
    version = (current["version"] + 1) if current else 1
    created_at = current["created_at"] if current else now
    created_by = current["created_by"] if current else by
    with graph.lock:
        graph.con.execute(
            "DELETE FROM k_items WHERE repo = ? AND layer = ? AND cid = ?",
            [repo, layer, cid])
        graph.con.execute(
            "INSERT INTO k_items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [repo, layer, cid, json.dumps(payload, default=str),
             json.dumps(prov), json.dumps(rels), status, version,
             float(confidence), owner, created_by, by, created_at, now])
    _audit(graph, repo, layer, cid, "created" if not current else "updated", by, "")
    return get(graph, repo, layer, cid)


def create(graph, repo: str, layer: str, cid: str, *, payload: dict,
           provenance=None, relationships=None, status: str = "Draft",
           confidence: float = 1.0, owner: str = "", by: str = "platform") -> dict:
    """Add a brand-new item. Fails if the id already exists in the layer."""
    if get(graph, repo, layer, cid) is not None:
        raise KnowledgeError(f"{cid!r} already exists in {repo}/{layer}")
    return put(graph, repo, layer, cid, payload=payload, provenance=provenance,
               relationships=relationships, status=status, confidence=confidence,
               owner=owner, by=by)


def update(graph, repo: str, layer: str, cid: str, *, by: str,
           payload: dict | None = None, provenance=None, relationships=None,
           confidence: float | None = None, owner: str | None = None,
           add_provenance: str | None = None, note: str = "") -> dict:
    """Edit an existing item: merges the fields you pass, bumps the version,
    records ``updated_by``. Editing an **Approved or Published** item re-opens
    it to *In Review* - an approved meaning is never silently replaced.

    ``add_provenance`` appends one source tag (e.g. a customer confirmed a
    concept the standard already had) without dropping the others.
    """
    current = get(graph, repo, layer, cid)
    if current is None:
        raise KnowledgeError(f"no {cid!r} in {repo}/{layer}")
    new_payload = {**current["payload"], **payload} if payload is not None else current["payload"]
    new_prov = list(current["provenance"]) if provenance is None else list(provenance)
    if add_provenance:
        new_prov = new_prov + [add_provenance]
    new_rels = current["relationships"] if relationships is None else relationships
    new_conf = current["confidence"] if confidence is None else confidence
    new_owner = current["owner"] if owner is None else owner
    # Re-open a trusted item rather than overwrite a decision in place.
    status = "In Review" if current["approval_status"] in _TRUSTED else current["approval_status"]
    out = put(graph, repo, layer, cid, payload=new_payload, provenance=new_prov,
              relationships=new_rels, status=status, confidence=new_conf,
              owner=new_owner, by=by)
    if note:
        _audit(graph, repo, layer, cid, "note", by, note)
    return out


def set_status(graph, repo: str, layer: str, cid: str, status: str, *,
               by: str, note: str = "") -> dict:
    """Move an item along the review lifecycle, obeying the allowed
    transitions (Draft -> In Review -> Approved -> Published)."""
    status = _check_status(status)
    current = get(graph, repo, layer, cid)
    if current is None:
        raise KnowledgeError(f"no {cid!r} in {repo}/{layer}")
    now = current["approval_status"]
    if status != now and status not in _TRANSITIONS.get(now, set()):
        allowed = ", ".join(sorted(_TRANSITIONS.get(now, set()))) or "nothing"
        raise KnowledgeError(f"cannot move {cid!r} from {now} to {status}; allowed: {allowed}")
    with graph.lock:
        graph.con.execute(
            "UPDATE k_items SET approval_status = ?, updated_by = ?, updated_at = ?"
            " WHERE repo = ? AND layer = ? AND cid = ?",
            [status, by, _now(), repo, layer, cid])
    _audit(graph, repo, layer, cid, f"status:{status}", by, note)
    return get(graph, repo, layer, cid)


def delete(graph, repo: str, layer: str, cid: str, *, by: str = "platform") -> bool:
    """Remove an item. Returns True if one was removed."""
    ensure(graph)
    if get(graph, repo, layer, cid) is None:
        return False
    with graph.lock:
        graph.con.execute("DELETE FROM k_items WHERE repo = ? AND layer = ? AND cid = ?",
                          [repo, layer, cid])
    _audit(graph, repo, layer, cid, "deleted", by, "")
    return True


# -- reads -------------------------------------------------------------------- #
def get(graph, repo: str, layer: str, cid: str) -> dict | None:
    ensure(graph)
    rows = graph.sql(
        "SELECT repo, layer, cid, payload, provenance, relationships,"
        " approval_status, version, confidence, owner, created_by, updated_by,"
        " created_at, updated_at FROM k_items"
        " WHERE repo = ? AND layer = ? AND cid = ?", [repo, layer, cid])
    return _row(rows[0]) if rows else None


def items(graph, repo: str | None = None, layer: str | None = None,
          status: str | None = None) -> list[dict]:
    """Every item, optionally filtered by repository, layer and status."""
    ensure(graph)
    sql = ("SELECT repo, layer, cid, payload, provenance, relationships,"
           " approval_status, version, confidence, owner, created_by, updated_by,"
           " created_at, updated_at FROM k_items WHERE 1 = 1")
    args: list = []
    if repo is not None:
        sql += " AND repo = ?"; args.append(repo)
    if layer is not None:
        sql += " AND layer = ?"; args.append(_check_layer(layer))
    if status is not None:
        sql += " AND approval_status = ?"; args.append(_check_status(status))
    sql += " ORDER BY layer, cid"
    return [_row(r) for r in graph.sql(sql, args)]


def search(graph, repo: str, query: str, layer: str | None = None) -> list[dict]:
    """Items whose id or payload text contains the query (case-insensitive)."""
    q = _norm(query)
    if not q:
        return []
    out = []
    for it in items(graph, repo=repo, layer=layer):
        hay = _norm(it["id"] + " " + json.dumps(it["payload"]))
        if q in hay:
            out.append(it)
    return out


def audit(graph, repo: str, layer: str | None = None,
          cid: str | None = None) -> list[dict]:
    ensure(graph)
    sql = "SELECT layer, cid, action, by_user, note, at_ts FROM k_audit WHERE repo = ?"
    args: list = [repo]
    if layer is not None:
        sql += " AND layer = ?"; args.append(layer)
    if cid is not None:
        sql += " AND cid = ?"; args.append(cid)
    sql += " ORDER BY seq"
    return [{"layer": r[0], "id": r[1], "action": r[2], "by": r[3],
             "note": r[4], "at": r[5]} for r in graph.sql(sql, args)]


def repositories(graph) -> list[dict]:
    """The repositories present in the store, with per-layer counts."""
    ensure(graph)
    rows = graph.sql(
        "SELECT repo, layer, count(*),"
        " sum(CASE WHEN approval_status IN ('Approved','Published') THEN 1 ELSE 0 END)"
        " FROM k_items GROUP BY repo, layer ORDER BY repo, layer")
    by_repo: dict[str, dict] = {}
    for repo, layer, total, trusted in rows:
        entry = by_repo.setdefault(repo, {"repo": repo, "layers": {}, "total": 0})
        entry["layers"][layer] = {"total": int(total), "trusted": int(trusted or 0)}
        entry["total"] += int(total)
    return list(by_repo.values())


def is_trusted(status: str) -> bool:
    return status in _TRUSTED


# -- seeding ------------------------------------------------------------------ #
def seed(graph, repo: str, layer: str, name: str, concepts: list[dict],
         version: int = 1) -> dict:
    """Load embedded platform knowledge into a layer, **once**.

    A concept is inserted (Approved, as shipped platform reference) only if its
    id is not already present, so a team's later edits survive a re-seed. The
    seed is recorded so we can tell what shipped versus what a person changed.

    Returns ``{added, skipped, total}``.
    """
    ensure(graph)
    layer = _check_layer(layer)
    added = skipped = 0
    for c in concepts:
        cid = str(c.get("id") or "").strip()
        if not cid:
            continue
        if get(graph, repo, layer, cid) is not None:
            skipped += 1
            continue
        payload = {k: v for k, v in c.items()
                   if k not in ("id", "relationships", "provenance", "confidence", "owner")}
        put(graph, repo, layer, cid, payload=payload,
            provenance=c.get("provenance") or ["PLATFORM_REFERENCE"],
            relationships=c.get("relationships"), status="Approved",
            confidence=float(c.get("confidence", 1.0)),
            owner=c.get("owner", ""), by="platform")
        added += 1
    with graph.lock:
        graph.con.execute("DELETE FROM k_seeded WHERE repo = ? AND layer = ?", [repo, layer])
        graph.con.execute("INSERT INTO k_seeded VALUES (?, ?, ?, ?, ?)",
                          [repo, layer, name, int(version), _now()])
    return {"added": added, "skipped": skipped, "total": added + skipped}
