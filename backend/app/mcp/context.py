"""Request scope for layer tools. Tools read this; they do not take a layer argument."""

from __future__ import annotations

from contextvars import ContextVar

_layer: ContextVar = ContextVar("strata_layer", default=None)
_oid: ContextVar[str] = ContextVar("strata_oid", default="cpg")


def bind(layer, ontology_id: str):
    t1 = _layer.set(layer)
    t2 = _oid.set(ontology_id or "cpg")
    return t1, t2


def reset(tokens) -> None:
    try:
        _layer.reset(tokens[0])
        _oid.reset(tokens[1])
    except ValueError:
        # The SSE worker is a different context than the token. Drop the scope.
        _layer.set(None)
        _oid.set("cpg")


def layer():
    value = _layer.get()
    if value is None:
        raise RuntimeError("no ontology layer is bound to this request")
    return value


def ontology_id() -> str:
    return _oid.get() or "cpg"


def ontology_view() -> dict:
    """The ontology view the layer tools read: Postgres (``ontology.*`` + AGE)
    when it is loaded and enabled, otherwise the DuckDB ``simple.view``."""
    from backend.app import config, pg_ontology
    oid = ontology_id()
    if config.ONTOLOGY_PG and pg_ontology.has_data(oid):
        return pg_ontology.view(oid)
    from ontology import simple
    return simple.view(layer().graph, oid)
