"""Phase 5 — RAG retrieval: the business vocabulary is embedded into pgvector
and a question retrieves the most relevant governed terms by vector similarity."""

from __future__ import annotations

import pytest

from backend.app.mcp.servers import call_tool
from backend.app.rag import embed as emb
from backend.app.rag.index import build_glossary, search


@pytest.fixture(scope="module", autouse=True)
def _glossary():
    # idempotent upsert; safe to run alongside the live index
    build_glossary()


def test_embed_shape_and_determinism():
    a = emb.embed_one("formula ingredient recipe")
    b = emb.embed_one("formula ingredient recipe")
    assert len(a) == emb.DIM == 384
    assert a == b                                     # deterministic for the same text


def test_build_glossary_indexes_the_vocabulary():
    out = build_glossary()
    assert out["indexed"] >= 17                        # at least the 17 CPG concepts


def test_search_finds_the_relevant_concept():
    hits = search("how many product formulas are there", k=3)
    assert hits, "expected at least one retrieved concept"
    assert any("formula" in h["term"].lower() for h in hits)
    assert 0.0 <= hits[0]["score"] <= 1.0
    assert hits == sorted(hits, key=lambda h: -h["score"])   # nearest first


def test_search_ranks_relevant_above_unrelated():
    hits = {h["term"].lower(): h["score"] for h in search("supplier of raw materials", k=10)}
    sup = max((s for t, s in hits.items() if "supplier" in t or "raw material" in t), default=0)
    brand = max((s for t, s in hits.items() if "brand" in t), default=0)
    assert sup > brand


def test_empty_query_returns_nothing():
    assert search("   ", k=5) == []


def test_semantic_search_tool_wraps_retrieval():
    out = call_tool("semantic", "semantic_search", {"query": "stability shelf life test", "k": 3})
    assert out["ok"] is True
    assert isinstance(out["data"]["concepts"], list) and out["data"]["concepts"]
