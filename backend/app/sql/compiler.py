"""Semantic compile is the only primary SQL path."""

from __future__ import annotations

from backend.app.mcp.semantic_tools import compile_metric_to_sql


def compile_sql(metric_id: str, *, dimensions: list | None = None, grain: str | None = None,
                entitlements: dict | None = None) -> dict:
    return compile_metric_to_sql(
        metric_id,
        dimensions=dimensions,
        grain=grain,
        entitlements=entitlements,
    )
