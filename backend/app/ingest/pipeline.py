"""Connect a data source end-to-end.

One call turns a folder of CSVs into a fully usable source: loaded into Postgres,
an ontology built from its tables, and governed metrics built from its columns —
so the chat and reports work on it immediately. Disconnecting removes all of it.
"""

from __future__ import annotations

from backend.app.ingest import source_loader
from backend.app.ingest.auto_metrics import build_metrics
from backend.app.ingest.auto_ontology import build_ontology


def connect_source(folder: str, source: str) -> dict:
    """Load → build ontology → build metrics. Returns a combined summary."""
    loaded = source_loader.load_source(folder, source)
    onto = build_ontology(source)
    metrics = build_metrics(source)
    return {
        "source": source,
        "schema": loaded["schema"],
        "rows": loaded["rows"],
        "tables": len(loaded["tables"]),
        "classes": onto["classes"],
        "relationships": onto["edges"],
        "metrics": metrics["metrics"],
    }


def disconnect_source(source: str) -> dict:
    return source_loader.drop_source(source)


def list_sources() -> list[dict]:
    return source_loader.list_sources()
