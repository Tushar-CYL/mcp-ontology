"""Publishing and versioning a repository's governed knowledge (Phase 5).

Only **approved** knowledge becomes active. Publishing:

* refuses a repository that fails validation with an *error*;
* freezes every Approved / Published item as a numbered, immutable version
  (the snapshot kept in ``k_versions``);
* moves each newly-published item's status to ``Published``;
* keeps every prior version, so a reviewer can compare and roll back.

``diff`` compares two versions as added / removed / changed (by layer + id).
"""

from __future__ import annotations

import json

from knowledge import store, validate

_PUBLISHABLE = ("Approved", "Published")


def _snapshot_item(item: dict) -> dict:
    return {k: item[k] for k in ("ontology_layer", "id", "payload", "provenance",
                                 "relationships", "approval_status", "version",
                                 "confidence", "owner")}


def publish(graph, repo: str, *, by: str, notes: str = "",
            require_valid: bool = True) -> dict:
    """Freeze the repository's approved knowledge as the next version.

    Refuses if nothing is approved, or (when ``require_valid``) if validation
    finds an error. Published items move to the ``Published`` status.
    """
    store.ensure(graph)
    if require_valid:
        report = validate.validate_repo(graph, repo)
        if not report["ok"]:
            errors = [i["message"] for i in report["issues"] if i["severity"] == "error"]
            raise store.KnowledgeError(
                "cannot publish: validation found "
                f"{len(errors)} error(s): {'; '.join(errors[:5])}")

    approved = [i for i in store.items(graph, repo=repo)
                if i["approval_status"] in _PUBLISHABLE]
    if not approved:
        raise store.KnowledgeError("nothing is approved yet; approve items before publishing")

    with graph.lock:
        number = graph.con.execute(
            "SELECT coalesce(max(version), 0) + 1 FROM k_versions WHERE repo = ?",
            [repo]).fetchone()[0]
        snapshot = [_snapshot_item(i) for i in approved]
        graph.con.execute(
            "INSERT INTO k_versions VALUES (?, ?, ?, ?, ?, ?)",
            [repo, number, store._now(), by, notes, json.dumps(snapshot, default=str)])
        # mark the Approved ones Published (Published ones stay Published)
        graph.con.execute(
            "UPDATE k_items SET approval_status = 'Published', updated_by = ?,"
            " updated_at = ? WHERE repo = ? AND approval_status = 'Approved'",
            [by, store._now(), repo])
    store._audit(graph, repo, None, f"v{number}", "published", by, notes)
    return version(graph, repo, number)


def versions(graph, repo: str) -> list[dict]:
    """The published versions of a repository (newest last), without snapshots."""
    store.ensure(graph)
    return [{"version": r[0], "published_at": r[1], "by": r[2], "notes": r[3],
             "items": r[4]}
            for r in graph.sql(
                "SELECT version, published_at, by_user, notes,"
                " json_array_length(snapshot) FROM k_versions"
                " WHERE repo = ? ORDER BY version", [repo])]


def version(graph, repo: str, number: int | None = None) -> dict:
    """One published version with its snapshot (the latest when no number)."""
    store.ensure(graph)
    if number is None:
        number = graph.one("SELECT max(version) FROM k_versions WHERE repo = ?", [repo])
        if number is None:
            raise KeyError(f"repository {repo!r} has no published version")
    rows = graph.sql("SELECT version, published_at, by_user, notes, snapshot"
                     " FROM k_versions WHERE repo = ? AND version = ?",
                     [repo, int(number)])
    if not rows:
        raise KeyError(f"no version {number} of repository {repo!r}")
    v, at, by, notes, snap = rows[0]
    return {"repo": repo, "version": v, "published_at": at, "by": by,
            "notes": notes, "items": json.loads(snap)}


def diff(graph, repo: str, a: int, b: int) -> dict:
    """What changed between two published versions, by (layer, id)."""
    old = {(i["ontology_layer"], i["id"]): i for i in version(graph, repo, a)["items"]}
    new = {(i["ontology_layer"], i["id"]): i for i in version(graph, repo, b)["items"]}

    def ref(k):
        return {"layer": k[0], "id": k[1]}

    changed = []
    for k in sorted(new.keys() & old.keys()):
        if (new[k]["payload"] != old[k]["payload"]
                or new[k]["relationships"] != old[k]["relationships"]
                or new[k]["provenance"] != old[k]["provenance"]):
            changed.append(ref(k))
    return {"from": a, "to": b,
            "added": [ref(k) for k in sorted(new.keys() - old.keys())],
            "removed": [ref(k) for k in sorted(old.keys() - new.keys())],
            "changed": changed}
