"""Build and search the business-vocabulary vector index.

The glossary is the business vocabulary a question is grounded against: the
governed **CPG concepts** (term + definition) and the governed **metrics**
(title + description). Each is embedded once and stored in
``semantic.glossary_term`` with its 384-d vector; retrieval is a cosine
nearest-neighbour search over that column (pgvector ``<=>``).
"""

from __future__ import annotations

from backend.app.db.engine import connect
from backend.app.rag import embed as emb


def _concept_terms() -> list[dict]:
    """The governed CPG concepts (from the reference repository)."""
    out: list[dict] = []
    try:
        from knowledge.repository import load
        for c in load("cpg_personal_care").all():
            out.append({
                "term_id": f"concept:{c.id}",
                "term": c.term,
                "definition": c.definition,
                "text": f"{c.term}. {', '.join(c.synonyms)}. {c.definition}",
            })
    except Exception:  # noqa: BLE001
        pass
    return out


def _metric_terms() -> list[dict]:
    """The governed metrics (from Postgres)."""
    out: list[dict] = []
    try:
        with connect(readonly=True) as con:
            rows = con.execute(
                "SELECT name, title, coalesce(description, '') AS d "
                "FROM semantic.metric_definition"
            ).fetchall()
        for r in rows:
            out.append({
                "term_id": f"metric:{r['name']}",
                "term": r["title"],
                "definition": r["d"],
                "text": f"{r['title']}. {r['d']}",
            })
    except Exception:  # noqa: BLE001
        pass
    return out


def _terms() -> list[dict]:
    seen: dict[str, dict] = {}
    for item in _concept_terms() + _metric_terms():
        seen.setdefault(item["term_id"], item)
    return list(seen.values())


def build_glossary() -> dict:
    """Embed the business vocabulary into ``semantic.glossary_term`` (upsert).
    Returns ``{"indexed": n}``."""
    terms = _terms()
    if not terms:
        return {"indexed": 0}
    vecs = emb.embed([t["text"] for t in terms])
    with connect() as con:
        for term, vec in zip(terms, vecs):
            con.execute(
                "INSERT INTO semantic.glossary_term (term_id, tenant_id, term, definition, embedding) "
                "VALUES (%s, 'default', %s, %s, %s::vector) "
                "ON CONFLICT (term_id) DO UPDATE SET "
                "term = EXCLUDED.term, definition = EXCLUDED.definition, embedding = EXCLUDED.embedding",
                [term["term_id"], term["term"], term["definition"], emb.to_pgvector(vec)],
            )
        con.commit()
    return {"indexed": len(terms)}


def search(query: str, k: int = 5) -> list[dict]:
    """The business terms most relevant to the question, nearest first.
    Returns ``[{term, definition, score}]`` with cosine score in [0, 1]."""
    if not (query or "").strip():
        return []
    k = max(1, min(int(k or 5), 10))
    qv = emb.to_pgvector(emb.embed_one(query))
    try:
        # Internal grounding lookup (not user SQL): the owner connection, which
        # is not filtered by the glossary's row-level security.
        with connect() as con:
            rows = con.execute(
                "SELECT term, definition, 1 - (embedding <=> %s::vector) AS score "
                "FROM semantic.glossary_term WHERE embedding IS NOT NULL "
                "ORDER BY embedding <=> %s::vector LIMIT %s",
                [qv, qv, k],
            ).fetchall()
        return [{"term": r["term"], "definition": r["definition"],
                 "score": round(float(r["score"]), 4)} for r in rows]
    except Exception:  # noqa: BLE001 - retrieval is best-effort
        return []
