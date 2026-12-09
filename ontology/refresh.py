"""Keep a live ontology fresh: the data moves on, so it is re-checked.

A schedule per ontology (every N hours) and a policy:

* ``off``     never check by itself (a person can still press "check now")
* ``notify``  when the data changed, rebuild into a new draft and ask the
              reviewer who certified it to look (or leave the draft to the owner)
* ``auto``    like notify, but when only the numbers moved and no definition did,
              publish the new version at once under the original certification

The live version keeps serving agents throughout: a refresh only ever creates a
draft, or (``auto``, numbers only) a new version certified by the same person.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone

from ontology import lifecycle as lc
from ontology import registry as reg

POLICIES = ("off", "notify", "auto")
MAX_HOURS = 24 * 366
_RUNNING: set[str] = set()
_GUARD = threading.Lock()
_NUMBER = re.compile(r"\d[\d,._]*")


# ---- the stored schedule ----------------------------------------------------

def get(graph, ontology_id: str) -> dict:
    """The schedule, the last check, and what the last check did."""
    reg.ensure(graph)
    rows = graph.sql("SELECT refresh_every_hours, refresh_policy, last_check_at, last_refresh_at,"
                     " last_refresh_result FROM eo_ontologies WHERE id = ?", [ontology_id])
    if not rows:
        raise KeyError(f"no ontology {ontology_id!r}")
    hours, policy, checked, refreshed, result = rows[0]
    try:
        last = json.loads(result) if result else None
    except ValueError:
        last = None
    next_due = None
    if hours and checked:
        next_due = datetime.fromtimestamp(
            datetime.fromisoformat(checked).timestamp() + hours * 3600, timezone.utc
        ).isoformat(timespec="seconds")
    return {"ontology": ontology_id, "every_hours": hours or None,
            "policy": policy or "off", "last_check_at": checked, "last_refresh_at": refreshed,
            "last_result": last, "next_due_at": next_due}


def set_schedule(graph, ontology_id: str, every_hours: int | None, policy: str, by: str) -> dict:
    row, who = lc._row(graph, ontology_id), lc._who(by)
    if not lc._can_work(graph, ontology_id, row, who):
        raise lc.NotAllowed("only the owner or an editor can change how often it is refreshed")
    if policy not in POLICIES:
        raise ValueError(f"policy must be one of {', '.join(POLICIES)}")
    if every_hours is not None and not (1 <= int(every_hours) <= MAX_HOURS):
        raise ValueError(f"refresh every 1 to {MAX_HOURS} hours, or turn it off")
    hours = int(every_hours) if every_hours else None
    lc._set(graph, ontology_id, refresh_every_hours=hours, refresh_policy=policy if hours else "off")
    reg._audit(graph, ontology_id, "refresh", "schedule", "scheduled", who,
               f"every {hours} h, policy {policy}" if hours else "turned off")
    return get(graph, ontology_id)


def _record(graph, ontology_id: str, result: dict, refreshed: bool = False) -> None:
    fields = {"last_check_at": reg._now(), "last_refresh_result": json.dumps(result, default=str)}
    if refreshed:
        fields["last_refresh_at"] = fields["last_check_at"]
    lc._set(graph, ontology_id, **fields)


# ---- what counts as a change -------------------------------------------------

def _plain(payload_json: str) -> str:
    """A definition with its numbers blurred: "120 records" and "150 records" are the
    same definition. A volume moving is the data's news, not a change to what it says."""
    return _NUMBER.sub("#", payload_json)


def material_changes(graph, ontology_id: str, live_version: int) -> list[str]:
    """The definitions that differ from the live version once numbers are ignored,
    as readable names ("field iot.devices.model")."""
    working = lc._working(graph, ontology_id)
    live = {(i["kind"], i["key"]): json.dumps(i["payload"], sort_keys=True, default=str)
            for i in reg.version(graph, ontology_id, live_version)["items"]
            if lc._is_definition(i["kind"], i["key"])}
    keys = (working.keys() - live.keys()) | (live.keys() - working.keys()) | {
        k for k in working.keys() & live.keys() if _plain(working[k]) != _plain(live[k])}
    return sorted(f"{kind} {key}" for kind, key in keys)


# ---- one refresh --------------------------------------------------------------

def _sources(graph, ontology_id: str) -> list[tuple[str, str]]:
    out = []
    for s in reg.get(graph, ontology_id)["sources"]:
        rows = graph.sql("SELECT origin FROM sources WHERE source_id = ?", [s["source_id"]])
        out.append((s["source_id"], rows[0][0] if rows else None))
    return out


def _signatures(graph, ontology_id: str) -> dict:
    return {sid: (graph.sql("SELECT signature FROM sources WHERE source_id = ?", [sid]) or [[None]])[0][0]
            for sid, _ in _sources(graph, ontology_id)}


def _delta_text(health: dict) -> str:
    parts = []
    for s in health["sources"]:
        if s.get("missing"):
            parts.append(f"{s['source_id']} is missing")
        elif s.get("rows_delta"):
            parts.append(f"{s['source_id']} {s['rows_delta']:+,} rows")
        elif s.get("changed"):
            parts.append(f"{s['source_id']} changed")
    return ", ".join(parts) or "the data changed"


def refresh(layer, ontology_id: str, by: str = "scheduler", policy: str | None = None,
            client=None, progress=None) -> dict:
    """Re-read the sources; if the data moved on, act on the policy."""
    with _GUARD:
        if ontology_id in _RUNNING:
            return {"action": "busy", "changed": False}
        _RUNNING.add(ontology_id)
    try:
        return _refresh(layer, ontology_id, by, policy, client, progress)
    finally:
        with _GUARD:
            _RUNNING.discard(ontology_id)


def _refresh(layer, ontology_id, by, policy, client, progress) -> dict:
    from ontology import simple
    graph = layer.graph
    row = lc._row(graph, ontology_id)
    live = row["live_version"]
    if not live:
        raise lc.LifecycleError("only a published ontology is refreshed: publish it first")
    sched = get(graph, ontology_id)
    policy = policy or (sched["policy"] if sched["policy"] != "off" else "notify")
    at = reg._now()

    errors = []
    for source_id, origin in _sources(graph, ontology_id):
        try:
            if not origin:
                raise FileNotFoundError("no origin recorded")
            loaded = layer.add_source(origin, source=source_id) or {}
            skipped = [w for w in loaded.get("warnings", []) if str(w).startswith("skipped")]
            if skipped:                  # a half-read source would drop things from the ontology
                raise RuntimeError("; ".join(str(w).splitlines()[0][:140] for w in skipped))
        except Exception as exc:  # noqa: BLE001 - one unreadable source must not stop the rest
            errors.append(f"{source_id}: {str(exc)[:160]}")
    if errors:
        result = {"at": at, "action": "error", "changed": False, "error": "; ".join(errors)}
        _record(graph, ontology_id, result)
        return result

    health = lc.health(graph, ontology_id)
    if not health.get("data_changed"):
        result = {"at": at, "action": "none", "changed": False, "summary": "Data unchanged."}
        _record(graph, ontology_id, result)
        return result

    sigs = _signatures(graph, ontology_id)
    last = sched["last_result"] or {}
    if last.get("signatures") == sigs and row["status"] in ("in_review", "changes_requested", "draft"):
        result = {**last, "at": at, "action": "already_waiting", "changed": True}
        _record(graph, ontology_id, result)
        return result

    token = simple.MANAGED.set(True)             # a rebuild is a draft, never a silent publish
    try:
        simple.build(layer, ontology_id, client=client, progress=progress)
    finally:
        simple.MANAGED.reset(token)
    changed_keys = material_changes(graph, ontology_id, live)
    material = len(changed_keys)
    ref = lc.ref(ontology_id, live)
    what = ("only numbers moved" if not material else
            f"{material} definition(s) differ from {ref}: " + ", ".join(changed_keys[:3])
            + (" and more" if material > 3 else ""))
    summary = f"Data changed ({_delta_text(health)}); {what}."
    result = {"at": at, "changed": True, "material": material, "changed_keys": changed_keys[:20],
              "summary": summary, "signatures": sigs}

    if policy == "auto" and material == 0:
        who = row["certified_by"] or row["owner_email"] or by
        lc._set(graph, ontology_id, status="certified",
                cert_hash=lc._fingerprint(lc._working(graph, ontology_id)))
        out = lc.publish(layer, ontology_id, who, f"Data refresh: {summary}",
                         extra_meta={"refresh": True, "refreshed_by": by})
        result.update(action="republished", version=out["version"])
        _record(graph, ontology_id, result, refreshed=True)
        return result

    reviewer = row["assigned_to"]
    if reviewer:
        lc._set(graph, ontology_id, status="in_review", assigned_to=reviewer, submitted_by=by,
                submitted_at=at, review_note=f"Data changed: {summary}")
        reg._audit(graph, ontology_id, "lifecycle", "in_review", "submitted", by,
                   f"for review by {reviewer} (data changed)")
        result["action"] = "sent_for_review"
    else:
        reg._audit(graph, ontology_id, "refresh", "data", "draft", by, summary)
        result["action"] = "draft_for_owner"
    _record(graph, ontology_id, result, refreshed=True)
    return result


# ---- the scheduler's tick ------------------------------------------------------

def tick(layer, now: float | None = None, client_factory=None) -> list[dict]:
    """Refresh every ontology whose schedule says it is due. Cheap to call often."""
    graph = layer.graph
    reg.ensure(graph)
    now = time.time() if now is None else now
    done = []
    for oid, hours, checked in graph.sql(
            "SELECT id, refresh_every_hours, last_check_at FROM eo_ontologies"
            " WHERE refresh_every_hours IS NOT NULL AND refresh_every_hours > 0"
            " AND live_version IS NOT NULL ORDER BY id"):
        if checked and now - datetime.fromisoformat(checked).timestamp() < hours * 3600:
            continue
        try:
            outcome = refresh(layer, oid, by="scheduler",
                              client=client_factory() if client_factory else None)
        except Exception as exc:  # noqa: BLE001 - one ontology must not stop the others
            outcome = {"action": "error", "changed": False, "error": str(exc)[:200]}
            _record(graph, oid, {"at": reg._now(), **outcome})
        done.append({"ontology": oid, **outcome})
    return done
