"""Customer process knowledge: how *this* organisation works.

Alongside the industry Process seed (platform reference), a customer can
describe their own operating model as free text and/or uploaded files. Those
activities override industry wording the same way a customer glossary overrides
industry term definitions: customer > industry > AI.
"""

from __future__ import annotations

import re
from pathlib import Path

from knowledge.repository import _key

KIND = "customer_process"
NOTE_KEY = "process:notes"
PATHS_KEY = "process:paths"
MAX_DEFINITION = 800


def parse_process_text(text: str) -> list[dict]:
    """Parse process notes into activity dicts {id, name, synonyms, definition, order}.

    Accepted lines (blank / ``#`` ignored):

        1. Formula development: We invent recipes in R&D.
        Assortment planning | range planning | Plan SKUs for next season.
        QC release — Batches must pass QC before release.
        Stage: Manufacturing
    """
    out: list[dict] = []
    seen: set[str] = set()
    order = 0
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Strip leading "1." / "1)" / "-" bullets
        line = re.sub(r"^(?:\d+[.)]\s*|[-*•]\s+)", "", line).strip()
        if not line:
            continue
        name = definition = ""
        synonyms: list[str] = []
        if "|" in line:
            parts = [p.strip() for p in line.split("|")]
            name = parts[0]
            if len(parts) > 2:
                synonyms = [s.strip() for s in parts[1].split(",") if s.strip()]
                definition = parts[2]
            elif len(parts) == 2:
                definition = parts[1]
        else:
            m = re.split(r"\s*:\s+|\s+[—–]\s+|\s+-\s+", line, maxsplit=1)
            if len(m) < 2:
                # bare activity name — keep with empty definition
                name, definition = line, ""
            else:
                name, definition = m[0].strip(), m[1].strip()
            paren = re.match(r"^(.*?)\s*\(([^)]*)\)\s*$", name)
            if paren:
                name = paren.group(1).strip()
                synonyms = [s.strip() for s in paren.group(2).split(",") if s.strip()]
        if not name:
            continue
        key = _key(name)
        if key in seen:
            continue
        seen.add(key)
        order += 1
        out.append({
            "id": f"customer.activity.{key}",
            "name": name,
            "synonyms": synonyms,
            "definition": (definition or "")[:MAX_DEFINITION].strip(),
            "stage": name,
            "order": order,
            "owner": "customer",
            "inputs": [],
            "outputs": [],
            "relationships": [],
        })
    # Wire a linear precedes spine for ordered customer activities
    for i, act in enumerate(out[:-1]):
        nxt = out[i + 1]["id"]
        act["relationships"] = [{"predicate": "precedes", "target": nxt}]
    return out


def read_process_files(paths: list[str]) -> str:
    """Concatenate readable process files (.md/.txt/.csv/.json/.yaml) as text."""
    chunks: list[str] = []
    for raw in paths or []:
        p = Path(str(raw).strip().strip('"'))
        if not p.exists() or not p.is_file():
            continue
        if p.suffix.lower() not in {".md", ".txt", ".csv", ".json", ".yaml", ".yml", ".log", ""}:
            # best-effort utf-8 for unknown text-like uploads
            if p.suffix.lower() in {".docx", ".pdf"}:
                continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if text.strip():
            chunks.append(f"# file: {p.name}\n{text.strip()}")
    return "\n\n".join(chunks)


def store(graph, ontology_id: str, *, notes: str = "", paths: list[str] | None = None,
          by: str = "you") -> dict:
    """Persist customer process inputs on the ontology and return parsed activities."""
    from ontology import registry as reg
    reg.get(graph, ontology_id)
    paths = list(paths or [])
    file_text = read_process_files(paths)
    combined = "\n\n".join(x for x in (notes or "", file_text) if x.strip())
    activities = parse_process_text(combined)
    reg.put(graph, ontology_id, "meaning", NOTE_KEY,
            {"text": notes or "", "by": by}, fact=True)
    reg.put(graph, ontology_id, "meaning", PATHS_KEY,
            {"paths": paths, "by": by}, fact=True)
    with graph.lock:
        graph.con.execute(
            "DELETE FROM eo_items WHERE ontology_id = ? AND kind = ?",
            [ontology_id, KIND])
    for a in activities:
        reg.put(graph, ontology_id, KIND, a["id"], {**a, "by": by}, fact=True)
    return {"activities": len(activities), "notes": bool((notes or "").strip()),
            "files": len(paths)}


def load_activities(graph, ontology_id: str) -> list[dict]:
    from ontology import registry as reg
    rows = reg.items(graph, ontology_id, kind=KIND)
    acts = [i["payload"] for i in rows]
    acts.sort(key=lambda a: (a.get("order") or 0, a.get("name") or ""))
    return acts


def apply_to_repo(graph, repo: str, activities: list[dict], *, by: str = "you") -> int:
    """Upsert customer activities into the governed PROCESS layer for ``repo``.

    Industry seed activities keep PLATFORM_REFERENCE; customer ones are
    HUMAN_CURATED / customer and Approved so retrieve() trusts them.
    """
    from knowledge import process
    process.ensure_seeded(graph, repo)
    n = 0
    for a in activities:
        aid = a["id"]
        existing = process.get(graph, repo, aid)
        payload = {
            "name": a.get("name", ""),
            "synonyms": list(a.get("synonyms") or []),
            "definition": a.get("definition") or "",
            "stage": a.get("stage") or a.get("name") or "",
            "owner": a.get("owner") or "customer",
            "inputs": list(a.get("inputs") or []),
            "outputs": list(a.get("outputs") or []),
        }
        rels = list(a.get("relationships") or [])
        if existing is None:
            process.create(
                graph, repo, aid,
                name=payload["name"], definition=payload["definition"],
                stage=payload["stage"], synonyms=payload["synonyms"],
                owner=payload["owner"], inputs=payload["inputs"],
                outputs=payload["outputs"], relationships=rels,
                provenance=["CUSTOMER_PROVIDED", "HUMAN_CURATED"],
                status="Approved", confidence=1.0, by=by)
        else:
            process.update(
                graph, repo, aid, by=by,
                name=payload["name"], definition=payload["definition"],
                stage=payload["stage"], synonyms=payload["synonyms"],
                owner=payload["owner"], inputs=payload["inputs"],
                outputs=payload["outputs"],
                relationships=rels,
                add_provenance="CUSTOMER_PROVIDED")
            process.set_status(graph, repo, aid, "Approved", by=by,
                               note="customer process")
        n += 1
    return n
