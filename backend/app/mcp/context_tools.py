"""Context tools. Scope, memory, and the Context pack engine. No SQL compiler."""

from __future__ import annotations

from backend.app.mcp import context as ctx


def _ok(data: dict) -> dict:
    return {"ok": True, "data": data, "error": None}


def _err(message: str) -> dict:
    return {"ok": False, "data": None, "error": message}


def get_user_scope(user_id: str) -> dict:
    role = "director" if "director" in (user_id or "").lower() else "manager"
    return _ok({
        "user_id": user_id or "anonymous",
        "role": role,
        "org_units": ["all"],
        "entitlements": {"tenant": "default", "role": role, "ontology": ctx.ontology_id()},
    })


def get_session_memory(session_id: str, k: int = 5) -> dict:
    """Recent conversation memory. ``session_id`` is ``"user_id|ontology_id"``
    (ontology defaults to the bound one). Returns the user's prior turns so a
    follow-up question can be understood in context."""
    user_id, _, ontology_id = (session_id or "").partition("|")
    ontology_id = ontology_id or ctx.ontology_id() or "cpg"
    k = min(int(k or 5), 10)
    from backend.app.memory.store import recall
    turns = recall(user_id or "anonymous", ontology_id, k=k)
    return _ok({"prior_turns": turns, "prior_metrics": [], "k": k})


def get_report_history(user_id: str, k: int = 10) -> dict:
    _ = user_id
    return _ok({"reports": [], "k": min(int(k or 10), 10)})


def get_preferred_grain(user_id: str, metric_id: str) -> dict:
    _ = (user_id, metric_id)
    return _ok({"grain": "all"})


def check_entitlement(user_id: str, resource: str) -> dict:
    allowed = str(resource or "").startswith("semantic.v_") or resource in ("report", "chat")
    return _ok({"user_id": user_id or "anonymous", "resource": resource, "allowed": allowed})


def ask_context(question: str, budget_chars: int = 2000) -> dict:
    """Same Context pack the Context section chat uses — sections, headline, lead."""
    try:
        from context import engine as engine
        out = engine.build(
            ctx.layer(),
            ctx.ontology_id(),
            (question or "").strip()[:1000],
            budget_chars=max(200, min(int(budget_chars or 2000), 8000)),
            client=None,
        )
    except Exception as exc:  # noqa: BLE001
        return _err(str(exc)[:240])
    steps = out.get("steps") or {}
    understand = steps.get("understand") or {}
    facts = steps.get("facts") or {}
    table = facts.get("table") or {}
    return _ok({
        "headline": out.get("headline") or "Answer",
        "explanation": out.get("explanation") or "",
        "detail": out.get("detail") or "",
        "sections": out.get("sections") or [],
        "things": [t.get("name") for t in (understand.get("things") or []) if t.get("name")],
        "columns": list(table.get("columns") or []),
        "rows": [list(r) for r in (table.get("rows") or [])],
        "sql": facts.get("sql"),
        "status": (steps.get("answer") or {}).get("status") or "not_enough",
    })
