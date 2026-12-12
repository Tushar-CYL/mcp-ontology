"""The life of an ontology: draft -> in review -> certified -> published.

    DRAFT              the creator builds and explores freely (ad hoc / R&D).
    IN REVIEW          assigned to a business domain expert, who reviews it.
    CHANGES REQUESTED  the reviewer sent it back with a comment.
    CERTIFIED          the reviewer signed it off. Only now can it be published.
    PUBLISHED          frozen as a numbered version, live for agents and the
                       repository, referred to by a unique id: ``oid@v3``.

Publishing freezes a snapshot (definitions, data contracts, who certified it,
what the sources looked like). Editing a published ontology starts a new draft:
the live version keeps serving agents until the new one is certified and
published, so nothing an agent relies on changes underneath it.

Every transition is checked (who may do it, from which state) and recorded in
the registry's audit log. The states live in ``eo_ontologies``; the frozen
versions in ``eo_versions``.
"""

from __future__ import annotations

import hashlib
import json

from ontology import registry as reg

STATES = ("draft", "in_review", "changes_requested", "certified", "published")
LABELS = {"draft": "Draft", "in_review": "In review",
          "changes_requested": "Changes requested", "certified": "Certified",
          "published": "Published"}


class LifecycleError(ValueError):
    """A transition that is not allowed, with a reason a person can act on."""


class NotAllowed(PermissionError):
    """The signed-in person may not do this step."""


# ----------------------------------------------------------------- helpers
def _who(by: str | None) -> str:
    return reg._norm_email(by) or "anonymous"


def ref(ontology_id: str, version: int | None) -> str:
    """The unique id an agent refers to: ``pharma@v3`` (or just the id)."""
    return f"{ontology_id}@v{int(version)}" if version else ontology_id


def parse_ref(text: str) -> tuple[str, int | None]:
    """``pharma@v3`` -> ("pharma", 3); ``pharma`` -> ("pharma", None)."""
    base, _, tail = str(text or "").partition("@")
    tail = tail.strip().lower().lstrip("v")
    return base.strip(), (int(tail) if tail.isdigit() else None)


def _row(graph, ontology_id: str) -> dict:
    reg.ensure(graph)
    rows = graph.sql(
        "SELECT status, assigned_to, submitted_by, submitted_at, review_note,"
        " certified_by, certified_at, certify_note, cert_mode, live_version, owner_email,"
        " cert_hash FROM eo_ontologies WHERE id = ?", [ontology_id])
    if not rows:
        raise KeyError(f"no ontology {ontology_id!r}")
    keys = ("status", "assigned_to", "submitted_by", "submitted_at", "review_note",
            "certified_by", "certified_at", "certify_note", "cert_mode",
            "live_version", "owner_email", "cert_hash")
    out = dict(zip(keys, rows[0]))
    out["status"] = out["status"] or "draft"
    for k in ("assigned_to", "submitted_by", "certified_by", "owner_email"):
        out[k] = reg._norm_email(out[k]) if k != "certified_by" else (out[k] or "")
    return out


def _set(graph, ontology_id: str, **fields) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    with graph.lock:
        graph.con.execute(f"UPDATE eo_ontologies SET {cols} WHERE id = ?",
                          [*fields.values(), ontology_id])


def _is_definition(kind: str, key: str) -> bool:
    """Is this part of what the ontology DEFINES? A record of how the last build
    went (`build:last`, `build:mode`) is bookkeeping: it is rewritten by every
    build, after the snapshot, and is not a change a reviewer should certify."""
    return not (kind == "meaning" and str(key).startswith("build:"))


def _working(graph, ontology_id: str) -> dict:
    """The working copy: every approved definition, keyed (kind, key) -> payload."""
    return {(i["kind"], i["key"]): json.dumps(i["payload"], sort_keys=True, default=str)
            for i in reg.items(graph, ontology_id, status="approved")
            if _is_definition(i["kind"], i["key"])}


def _fingerprint(working: dict) -> str:
    blob = json.dumps(sorted(working.items()), default=str)
    return hashlib.sha1(blob.encode()).hexdigest()


def _changes_since_live(graph, ontology_id: str, live_version: int | None) -> dict:
    """What the working copy has that the live version does not."""
    working = _working(graph, ontology_id)
    if not live_version:
        return {"added": len(working), "removed": 0, "changed": 0, "total": len(working)}
    live = {(i["kind"], i["key"]): json.dumps(i["payload"], sort_keys=True, default=str)
            for i in reg.version(graph, ontology_id, live_version)["items"]
            if _is_definition(i["kind"], i["key"])}
    added = len(working.keys() - live.keys())
    removed = len(live.keys() - working.keys())
    changed = sum(1 for k in working.keys() & live.keys() if working[k] != live[k])
    return {"added": added, "removed": removed, "changed": changed,
            "total": added + removed + changed}


def _is_owner(row: dict, who: str) -> bool:
    return bool(who) and who == row["owner_email"]


def _can_work(graph, ontology_id: str, row: dict, who: str) -> bool:
    """May this person edit and submit: owner / editor / approver (not viewer)."""
    from ontology import rbac
    if not row["owner_email"] and not reg.roles(graph, ontology_id):
        return True  # unclaimed bootstrap
    return rbac.can(graph, ontology_id, who, "edit")


def _grant(graph, ontology_id: str, user: str, role: str = "approver") -> None:
    """Give a person a role. The first grant closes the "anyone may approve"
    bootstrap, so the owner is granted too, or they could not decide items."""
    user = reg._norm_email(user)
    if not user:
        return
    have = {r["user"] for r in reg.roles(graph, ontology_id)}
    if user not in have:
        reg.grant(graph, ontology_id, user, role)


# ------------------------------------------------------------------ status
def status(graph, ontology_id: str, viewer: str | None = None) -> dict:
    """Where the ontology is, what changed, and what this viewer may do next."""
    row = _row(graph, ontology_id)
    who = _who(viewer)
    live = row["live_version"]
    changes = _changes_since_live(graph, ontology_id, live)
    state = row["status"]
    note = ""
    if state == "certified" and row["cert_hash"] and \
            _fingerprint(_working(graph, ontology_id)) != row["cert_hash"]:
        # Edited after the reviewer signed off: the certificate no longer
        # covers this copy, so it goes back to a draft.
        state = "draft"
        note = "Changed after it was certified: submit it for review again."
    elif state == "published" and changes["total"]:
        # An edit after publishing starts a new draft. The live version is
        # untouched and keeps serving agents until the new one is published.
        state = "draft"
        note = (f"{changes['total']} change(s) since v{live}: this is a new draft. "
                f"Agents keep using v{live} until the new version is published.")
    from ontology import rbac
    can_work = _can_work(graph, ontology_id, row, who)
    is_reviewer = bool(who) and who == row["assigned_to"]
    allowed = []
    if can_work and state in ("draft", "changes_requested"):
        if rbac.can(graph, ontology_id, who, "submit"):
            allowed.append("submit")
        if not row["assigned_to"] and rbac.can(graph, ontology_id, who, "certify_self"):
            allowed.append("certify_self")
    if is_reviewer and state == "in_review":
        if rbac.can(graph, ontology_id, who, "certify"):
            allowed.append("certify")
        allowed.append("request_changes")
    if state == "certified" and rbac.can(graph, ontology_id, who, "publish") and (
            can_work or is_reviewer or who == reg._norm_email(row["certified_by"])):
        allowed.append("publish")
    rbac_info = rbac.capabilities(graph, ontology_id, who)
    return {
        "ontology_id": ontology_id, "status": state, "label": LABELS[state],
        "recorded_status": row["status"], "note": note,
        "assigned_to": row["assigned_to"], "submitted_by": row["submitted_by"],
        "submitted_at": row["submitted_at"], "review_note": row["review_note"] or "",
        "certified_by": row["certified_by"], "certified_at": row["certified_at"],
        "certify_note": row["certify_note"] or "", "cert_mode": row["cert_mode"],
        "live_version": live, "live_ref": ref(ontology_id, live) if live else None,
        "changes_since_live": changes, "allowed": allowed,
        "owner": row["owner_email"],
        "rbac": rbac_info,
    }


# ------------------------------------------------------------- transitions
def submit_for_review(graph, ontology_id: str, by: str, reviewer: str, note: str = "") -> dict:
    """Hand the draft to a business domain expert for review and certification."""
    row, who, reviewer = _row(graph, ontology_id), _who(by), reg._norm_email(reviewer)
    if not reviewer or "@" not in reviewer:
        raise LifecycleError("name the reviewer by email (a business domain expert)")
    if reviewer == who:
        raise LifecycleError("assign someone else to review it; to certify it yourself, "
                             "use 'certify myself' (it is marked self-certified)")
    cur = status(graph, ontology_id, who)["status"]
    if not _can_work(graph, ontology_id, row, who):
        raise NotAllowed("only the owner or an editor can submit this ontology for review")
    if cur not in ("draft", "changes_requested", "in_review"):
        raise LifecycleError(f"it is {LABELS[cur].lower()}, not a draft: nothing to submit")
    # The reviewer must be able to open and decide on it. The owner stays able
    # to decide too (the first role granted ends the open bootstrap).
    _grant(graph, ontology_id, row["owner_email"] or who, "approver")
    _grant(graph, ontology_id, who, "approver")
    _grant(graph, ontology_id, reviewer, "approver")
    _set(graph, ontology_id, status="in_review", assigned_to=reviewer, submitted_by=who,
         submitted_at=reg._now(), review_note=note or "")
    reg._audit(graph, ontology_id, "lifecycle", "in_review", "submitted", who,
               f"for review by {reviewer}" + (f": {note}" if note else ""))
    return status(graph, ontology_id, who)


def request_changes(graph, ontology_id: str, by: str, note: str) -> dict:
    """The reviewer sends it back to the creator with a comment."""
    row, who = _row(graph, ontology_id), _who(by)
    if status(graph, ontology_id, who)["status"] != "in_review":
        raise LifecycleError("it is not waiting for review")
    if who != row["assigned_to"]:
        raise NotAllowed(f"only the assigned reviewer ({row['assigned_to']}) can do this")
    if not (note or "").strip():
        raise LifecycleError("say what needs to change, so the creator can fix it")
    _set(graph, ontology_id, status="changes_requested", review_note=note.strip())
    reg._audit(graph, ontology_id, "lifecycle", "changes_requested", "changes requested",
               who, note.strip())
    return status(graph, ontology_id, who)


def certify(graph, ontology_id: str, by: str, note: str = "",
            acknowledge_conflicts: bool = False) -> dict:
    """Sign the ontology off. The reviewer certifies; with no reviewer assigned
    the owner may certify it themselves, and that is recorded as such."""
    row, who = _row(graph, ontology_id), _who(by)
    cur = status(graph, ontology_id, who)["status"]
    reviewer = row["assigned_to"]
    if reviewer:
        if cur != "in_review":
            raise LifecycleError("it is not waiting for review")
        if who != reviewer:
            raise NotAllowed(f"only the assigned reviewer ({reviewer}) can certify it")
        mode = "reviewer"
    else:
        if cur not in ("draft", "changes_requested"):
            raise LifecycleError(f"it is {LABELS[cur].lower()}: nothing to certify")
        if not _can_work(graph, ontology_id, row, who):
            raise NotAllowed("only the owner can certify an ontology that has no reviewer")
        mode = "self"
    from ontology import simple
    checks = simple.view(graph, ontology_id)["summary"]["checks"]
    conflicts = int(checks.get("conflict", 0))
    if conflicts and not acknowledge_conflicts:
        raise LifecycleError(
            f"{conflicts} field(s) where the data disagrees with the meaning are still open. "
            "Fix them, or certify and acknowledge them (they are recorded).")
    fingerprint = _fingerprint(_working(graph, ontology_id))
    stamp = reg._now()
    detail = (note or "").strip()
    if conflicts:
        detail = (detail + " " if detail else "") + f"[acknowledged {conflicts} open conflict(s)]"
    _set(graph, ontology_id, status="certified", certified_by=who, certified_at=stamp,
         certify_note=detail, cert_mode=mode, cert_hash=fingerprint)
    reg._audit(graph, ontology_id, "lifecycle", "certified",
               "certified" if mode == "reviewer" else "self-certified", who, detail)
    return status(graph, ontology_id, who)


def _source_state(graph, ontology_id: str) -> list[dict]:
    """What the sources looked like when this was published (frozen into the
    version, and compared against later to say whether the data moved on)."""
    out = []
    for s in reg.get(graph, ontology_id)["sources"]:
        row = graph.sql("SELECT signature, built_at, tables, rows FROM sources"
                        " WHERE source_id = ?", [s["source_id"]])
        sig, built, tables, rows = row[0] if row else (None, None, None, None)
        out.append({"source_id": s["source_id"], "signature": sig,
                    "built_at": str(built) if built else None,
                    "tables": tables, "rows": rows})
    return out


def publish(layer, ontology_id: str, by: str, notes: str = "",
            extra_meta: dict | None = None) -> dict:
    """Freeze a certified ontology as the next live version."""
    graph = layer.graph
    row, who = _row(graph, ontology_id), _who(by)
    st = status(graph, ontology_id, who)
    if st["status"] != "certified":
        raise LifecycleError(
            "only a certified ontology can be published "
            + ("(it was changed after it was certified: certify it again)"
               if row["status"] == "certified" else
               f"(it is {LABELS[st['status']].lower()}: submit it for review and certify it first)"))
    if "publish" not in st["allowed"]:
        raise NotAllowed("only the owner, the reviewer or the certifier can publish it")
    previous = row["live_version"]
    changes = _changes_since_live(graph, ontology_id, previous)
    from ontology import publish as pub
    meta = {"certified_by": row["certified_by"], "certified_at": row["certified_at"],
            "cert_mode": row["cert_mode"], "certify_note": row["certify_note"],
            "published_by": who, "previous_version": previous,
            "changes": changes, "sources": _source_state(graph, ontology_id),
            **(extra_meta or {})}
    version = pub.publish_version(layer, ontology_id, by=who, notes=notes,
                                  state="published", meta=meta)
    number = version["version"]
    _set(graph, ontology_id, status="published", live_version=number)
    reg._audit(graph, ontology_id, "lifecycle", "published", "published", who,
               f"{ref(ontology_id, number)}" + (f": {notes}" if notes else ""))
    out = status(graph, ontology_id, who)
    out["version"] = number
    out["ref"] = ref(ontology_id, number)
    return out


def history(graph, ontology_id: str) -> list[dict]:
    """The lifecycle story, newest last: who did what, and when."""
    return [e for e in reg.audit(graph, ontology_id)
            if e["kind"] in ("lifecycle", "version")]


# ------------------------------------------------------------- repository
def health(graph, ontology_id: str) -> dict:
    """Is a live ontology still current? Compares what its sources looked like
    when it was published with what they look like now (the data moves on)."""
    row = _row(graph, ontology_id)
    live = row["live_version"]
    if not live:
        return {"state": "not_live", "label": "Not published", "sources": []}
    meta = reg.version(graph, ontology_id, live).get("meta") or {}
    frozen = {s["source_id"]: s for s in meta.get("sources", [])}
    if not frozen:
        # Published before the data was recorded at publish time.
        return {"state": "unknown", "label": "Not tracked (published before data was recorded)",
                "sources": [], "data_changed": None, "last_refresh": None}
    out, last = [], None
    for source_id, then in frozen.items():
        cur = graph.sql("SELECT signature, built_at, rows FROM sources WHERE source_id = ?",
                        [source_id])
        sig, built, rows = cur[0] if cur else (None, None, None)
        changed = (sig != then.get("signature")) if cur else True
        delta = (rows or 0) - (then.get("rows") or 0) if cur else None
        out.append({"source_id": source_id, "changed": bool(changed),
                    "rows_then": then.get("rows"), "rows_now": rows,
                    "rows_delta": delta, "built_at": str(built) if built else None,
                    "missing": not cur})
        if built and (last is None or str(built) > last):
            last = str(built)
    changed = [s for s in out if s["changed"]]
    state = "stale" if changed else "current"
    label = ("Data changed since this version was published" if changed
             else "Data unchanged since publishing")
    return {"state": state, "label": label, "data_changed": bool(changed),
            "sources": out, "last_refresh": last}


def _counts(items: list[dict]) -> dict:
    by: dict[str, int] = {}
    for i in items:
        by[i["kind"]] = by.get(i["kind"], 0) + 1
    return {"things": by.get("concept", 0), "fields": by.get("mapping", 0),
            "links": by.get("relationship", 0), "metrics": by.get("metric", 0)}


def repository(graph, viewer: str | None = None) -> list[dict]:
    """Every ontology that is live: the product shelf. Published ontologies are
    shared (visible to every signed-in person); only their drafts are private."""
    who = _who(viewer)
    out = []
    for o in reg.list_ontologies(graph):
        live = o.get("live_version")
        if not live or not reg.published_versions(graph, o["id"]):
            continue
        st = status(graph, o["id"], who)
        v = reg.version(graph, o["id"], live)
        meta = v.get("meta") or {}
        out.append({
            "id": o["id"], "ref": ref(o["id"], live), "name": o["name"],
            "domain": o["domain"], "owner": o["owner_email"],
            "version": live, "versions": len(reg.published_versions(graph, o["id"])),
            "published_at": v["published_at"], "published_by": v["by"],
            "certified_by": meta.get("certified_by") or st["certified_by"],
            "certified_at": meta.get("certified_at") or st["certified_at"],
            "cert_mode": meta.get("cert_mode") or st["cert_mode"],
            "sources": [s["source_id"] for s in o["sources"]],
            "counts": _counts(v["items"]),
            "pending_changes": st["changes_since_live"]["total"],
            "status": st["status"], "status_label": st["label"],
            "health": health(graph, o["id"]),
            "mine": bool(who) and (who == o["owner_email"]
                                   or reg.has_role(graph, o["id"], who)),
        })
    return sorted(out, key=lambda r: str(r["published_at"]), reverse=True)


def inbox(graph, viewer: str) -> dict:
    """What is waiting for this person: ontologies to review, and ones a
    reviewer sent back to them."""
    who = _who(viewer)
    reg.ensure(graph)
    to_review, returned = [], []
    for oid, name, by, at, note in graph.sql(
            "SELECT id, name, submitted_by, submitted_at, review_note FROM eo_ontologies"
            " WHERE status = 'in_review' AND lower(trim(coalesce(assigned_to, ''))) = ?"
            " ORDER BY submitted_at", [who]):
        to_review.append({"id": oid, "name": name, "submitted_by": by,
                          "submitted_at": at, "note": note or ""})
    for oid, name, note, assigned in graph.sql(
            "SELECT id, name, review_note, assigned_to FROM eo_ontologies"
            " WHERE status = 'changes_requested'"
            " AND lower(trim(coalesce(owner_email, ''))) = ?", [who]):
        returned.append({"id": oid, "name": name, "reviewer": assigned, "note": note or ""})
    return {"to_review": to_review, "returned": returned}
