"""Pick a running example from the data that best illustrates the domain."""

from __future__ import annotations

from datetime import datetime, timezone

from api.service import MiddleLayer


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pick_running_example(layer, source: str) -> dict | None:
    """Pick a representative record that demonstrates the domain well."""
    try:
        bundle = layer._bundle(source)
    except KeyError:
        return None
    
    # Priority: find a class with rich connections
    candidates = []
    for cls_name, cls in bundle.onto.classes.items():
        # Prefer classes with time column and dimensions (richer context)
        score = 0
        if cls.time_column:
            score += 2
        if cls.dimensions:
            score += len(cls.dimensions)
        if cls.measures:
            score += 1
        if cls_name.lower() in ('order', 'customer', 'product', 'orderline', 'order_line'):
            score += 3  # Core business entities
        candidates.append((score, cls_name, cls))
    
    if not candidates:
        return None
    
    candidates.sort(key=lambda x: -x[0])
    best_cls = candidates[0][1]
    cls = bundle.onto.classes[best_cls]
    
    # Get a sample key from the graph
    try:
        row = layer.graph.sql(
            "SELECT nkey FROM nodes WHERE class = ? AND source_id = ? LIMIT 1",
            [best_cls, source]
        )
        if not row:
            return None
        sample_key = row[0][0]
    except Exception:
        return None
    
    # Get the display label for this entity
    try:
        label_row = layer.graph.sql(
            "SELECT label FROM nodes WHERE source_id = ? AND class = ? AND nkey = ? LIMIT 1",
            [source, best_cls, sample_key]
        )
        label = label_row[0][0] if label_row else sample_key
    except Exception:
        label = sample_key
    
    return {
        "class": best_cls,
        "key": sample_key,
        "label": label,
        "source": source,
        "description": f"{best_cls} {sample_key}",
        "picked_at": _now(),
    }


def format_running_example(example: dict | None) -> str:
    """Format running example for display."""
    if not example:
        return "No example available"
    return f"Following {example['class']} {example['key']}"


def get_running_example_for_source(layer, source: str) -> dict | None:
    """Get or create a running example for a source."""
    return pick_running_example(layer, source)