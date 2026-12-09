"""The Process ontology layer: reusable business *activities* and their flow.

This is the new, third layer the manager asked for (alongside Data and Domain).
It holds the business process - for the pilot, the CPG personal-care R&D /
Formulation flow - as governed, team-editable activities: a product brief,
formulation, bench and stability trials, approval, pilot batch and launch.

Unlike a fixed sequence, the flow **branches and loops**: a failed stability
test sends the formula back to formulation. So an activity's relationships use,
besides the forward ``precedes`` / ``depends_on`` spine and cross-layer
``produces`` / ``uses`` links to Domain concepts:

* ``branches_to`` - a conditional alternative path (e.g. a failed check retries
  the batch);
* ``repeats_to`` - a loop back to an earlier activity (e.g. rework the formula).

Activities seed from ``knowledge/data/<name>_process.json`` into the governed
:mod:`knowledge.store` under the ``PROCESS`` layer.
"""

from __future__ import annotations

import json
from pathlib import Path

from knowledge import store
from knowledge.repository import DEFAULT

LAYER = "PROCESS"
_DATA = Path(__file__).parent / "data"

# Predicates that move the flow forward (the spine) and that branch or loop.
SPINE = ("precedes", "depends_on")
BRANCHING = ("branches_to", "repeats_to")


def seed_name(name: str = DEFAULT) -> str:
    """The process seed file name for a domain repository name."""
    return f"{name}_process"


def _read_seed(name: str = DEFAULT) -> tuple[dict, list[dict]]:
    path = _DATA / f"{seed_name(name)}.json"
    if not path.exists():
        from knowledge import chains
        if name in chains.INDUSTRIES:
            return chains.process_seed(name)
        raise FileNotFoundError(f"no process seed for {name!r} ({path})")
    raw = json.loads(path.read_text(encoding="utf-8"))
    meta = {k: raw.get(k) for k in ("domain", "function", "subdomain",
                                    "version", "source", "description")}
    return meta, list(raw.get("activities", []))


def seed(graph, name: str = DEFAULT) -> dict:
    """Load the shipped process seed into the store's PROCESS layer (idempotent).

    Each activity is inserted Approved with provenance ``PLATFORM_REFERENCE``;
    activities a team already edited are left untouched. Stored under the same
    repository key as the Domain layer, so the two layers sit together.
    """
    meta, activities = _read_seed(name)
    prepared = [{
        "id": a["id"],
        "name": a.get("name", ""),
        "synonyms": a.get("synonyms", []),
        "definition": a.get("definition", ""),
        "stage": a.get("stage", ""),
        "owner": a.get("owner", ""),
        "inputs": a.get("inputs", []),
        "outputs": a.get("outputs", []),
        "order": a.get("order", 0),
        "relationships": a.get("relationships", []),
        "provenance": ["PLATFORM_REFERENCE"],
    } for a in activities]
    out = store.seed(graph, name, LAYER, seed_name(name), prepared,
                     version=int(meta.get("version", 1)))
    out["repo"] = name
    return out


def ensure_seeded(graph, name: str = DEFAULT) -> None:
    if not store.items(graph, repo=name, layer=LAYER):
        seed(graph, name)


# -- reads -------------------------------------------------------------------- #
def activities(graph, repo: str = DEFAULT, status: str | None = None) -> list[dict]:
    return store.items(graph, repo=repo, layer=LAYER, status=status)


def get(graph, repo: str, aid: str) -> dict | None:
    return store.get(graph, repo, LAYER, aid)


def search(graph, repo: str, query: str) -> list[dict]:
    return store.search(graph, repo, query, layer=LAYER)


def flow(graph, repo: str = DEFAULT) -> dict:
    """The process as an ordered spine plus its branches and loops.

    - ``stages``: the activities ordered by following the ``precedes`` spine
      from the start activity (the one nothing precedes);
    - ``loops``: every ``branches_to`` / ``repeats_to`` link, so the UI can
      draw the rework paths (e.g. failed Stability -> back to Formulation).
    """
    rows = {a["id"]: a for a in activities(graph, repo)}
    if not rows:
        return {"stages": [], "loops": []}

    precedes: dict[str, list[str]] = {aid: [] for aid in rows}
    has_incoming: set[str] = set()
    loops: list[dict] = []
    for aid, a in rows.items():
        for rel in a["relationships"]:
            pred, target = rel["predicate"], rel["target"]
            if pred == "precedes" and target in rows:
                precedes[aid].append(target)
                has_incoming.add(target)
            elif pred == "depends_on" and target in rows:
                # a depends_on b  <=>  b precedes a
                precedes.setdefault(target, []).append(aid)
                has_incoming.add(aid)
            elif pred in BRANCHING and target in rows:
                loops.append({"from": aid, "predicate": pred, "to": target,
                              "confidence": rel.get("confidence", 1.0)})

    roots = [aid for aid in rows if aid not in has_incoming]
    start = sorted(roots)[0] if roots else sorted(rows)[0]

    ordered: list[str] = []
    seen: set[str] = set()
    stack = [start]
    while stack:
        aid = stack.pop(0)
        if aid in seen:
            continue
        seen.add(aid)
        ordered.append(aid)
        # follow the forward spine; deterministic order
        stack = sorted(precedes.get(aid, [])) + stack
    # append any activity the spine did not reach (defensive, keeps all visible)
    for aid in sorted(rows):
        if aid not in seen:
            ordered.append(aid)

    return {"stages": [rows[aid] for aid in ordered], "loops": loops}


class Matcher:
    """Resolve a name to a Process activity by name or synonym (case / plural
    insensitive). Built from the governed activities."""

    def __init__(self, acts: list[dict]):
        from knowledge.store import _key
        self._by_id = {a["id"]: a for a in acts}
        self._by_key: dict[str, dict] = {}
        for a in acts:
            payload = a.get("payload", {})
            names = [payload.get("name", "")] + list(payload.get("synonyms", []))
            for name in names:
                if name:
                    self._by_key.setdefault(_key(name), a)

    def match(self, name: str) -> dict | None:
        from knowledge.store import _key
        return self._by_key.get(_key(name)) if name else None

    def get(self, aid: str) -> dict | None:
        return self._by_id.get(aid)


def matcher(graph, repo: str = DEFAULT, *, trusted_only: bool = True) -> Matcher:
    rows = activities(graph, repo)
    if trusted_only:
        rows = [a for a in rows if store.is_trusted(a["approval_status"])]
    return Matcher(rows)


# -- writes ------------------------------------------------------------------- #
def create(graph, repo: str, aid: str, *, name: str, definition: str = "",
           stage: str = "", synonyms: list[str] | None = None, owner: str = "",
           inputs: list[str] | None = None, outputs: list[str] | None = None,
           relationships=None, provenance=None, status: str = "Draft",
           confidence: float = 1.0, by: str = "platform") -> dict:
    payload = {"name": name, "synonyms": list(synonyms or []),
               "definition": definition, "stage": stage, "owner": owner,
               "inputs": list(inputs or []), "outputs": list(outputs or [])}
    return store.create(graph, repo, LAYER, aid, payload=payload,
                        provenance=provenance or ["HUMAN_CURATED"],
                        relationships=relationships, status=status,
                        confidence=confidence, owner=owner, by=by)


def update(graph, repo: str, aid: str, *, by: str, **fields) -> dict:
    payload_keys = {"name", "definition", "stage", "synonyms", "owner",
                    "inputs", "outputs"}
    payload = {k: fields.pop(k) for k in list(fields) if k in payload_keys}
    return store.update(graph, repo, LAYER, aid, by=by,
                        payload=payload or None, **fields)


def set_status(graph, repo: str, aid: str, status: str, *, by: str, note: str = "") -> dict:
    return store.set_status(graph, repo, LAYER, aid, status, by=by, note=note)


def delete(graph, repo: str, aid: str, *, by: str = "platform") -> bool:
    return store.delete(graph, repo, LAYER, aid, by=by)
