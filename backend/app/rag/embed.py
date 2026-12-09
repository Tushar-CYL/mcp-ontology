"""Sentence embeddings for RAG, via fastembed (ONNX, no PyTorch).

Model: ``BAAI/bge-small-en-v1.5`` — 384 dimensions, matching the
``semantic.glossary_term.embedding vector(384)`` column and its HNSW index. The
model is loaded once per process (first call ~ a few seconds) and cached.
"""

from __future__ import annotations

from functools import lru_cache

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIM = 384


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding(model_name=MODEL_NAME)


def available() -> bool:
    try:
        import fastembed  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def embed(texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts to unit-length 384-d vectors."""
    return [list(map(float, v)) for v in _model().embed([t or "" for t in texts])]


def embed_one(text: str) -> list[float]:
    return embed([text])[0]


def to_pgvector(vec: list[float]) -> str:
    """A pgvector literal, e.g. ``[0.1,0.2,...]`` for ``%s::vector``."""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
