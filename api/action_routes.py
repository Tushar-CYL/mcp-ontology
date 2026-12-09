"""REST API for governed business Actions (``/api/onto/{oid}/actions/...``).

Dry-run and run change (or refuse to change) operational records under deny /
approval rules. Approvals is the inbox; Audit is the decision trail.
"""

from __future__ import annotations

from fastapi import Request
from pydantic import BaseModel, Field

from knowledge import actions as act
from ontology import registry as reg
from ontology import simple


class RunBody(BaseModel):
    record_id: str = Field(..., min_length=1, max_length=200)
    person_id: str = Field(..., min_length=1, max_length=80)
    industry: str = Field("cpg", min_length=1, max_length=40)


class DecideBody(BaseModel):
    person_id: str = Field(..., min_length=1, max_length=80)
    decision: str = Field(..., min_length=1, max_length=20)
    note: str = Field("", max_length=1000)


def register(app, platform, error) -> None:

    def guard(fn):
        try:
            return fn()
        except act.ActionError as exc:
            raise error(400, "BadRequest", str(exc)) from exc
        except KeyError as exc:
            raise error(404, "NotFound", str(exc).strip("'\"")) from exc
        except FileNotFoundError as exc:
            raise error(404, "NotFound", str(exc)) from exc
        except ValueError as exc:
            raise error(400, "BadRequest", str(exc)) from exc

    def state_of(request):
        return platform(request)

    def layer_of(request):
        return state_of(request).layer

    def view_of(request, oid: str) -> dict:
        g = layer_of(request).graph
        guard(lambda: reg.get(g, oid))
        return guard(lambda: simple.view(g, oid))

    def industry_of(raw: str | None, preferred: str | None = None) -> str:
        key = act.canonical_industry(raw) or act.canonical_industry(preferred)
        if not key:
            raise error(400, "BadRequest",
                        "industry must be cpg, pharma or retail")
        return key

    @app.get("/api/onto/{oid}/actions")
    def actions_list(oid: str, request: Request, industry: str | None = None):
        layer = layer_of(request)
        view = view_of(request, oid)
        key = industry_of(industry, preferred=view.get("domain") or oid)
        return guard(lambda: act.listing(layer, view, key))

    @app.get("/api/onto/{oid}/actions/roles")
    def actions_roles(oid: str, request: Request, industry: str = "cpg"):
        guard(lambda: reg.get(layer_of(request).graph, oid))
        return guard(lambda: act.roles_for(industry_of(industry)))

    @app.get("/api/onto/{oid}/actions/audit")
    def actions_audit(oid: str, request: Request, limit: int = 100):
        g = layer_of(request).graph
        guard(lambda: reg.get(g, oid))
        return {"audit": guard(lambda: act.list_audit(g, oid, limit=limit))}

    @app.get("/api/onto/{oid}/actions/{action_id}/options")
    def actions_options(oid: str, action_id: str, request: Request,
                        industry: str = "cpg", limit: int = 200):
        layer = layer_of(request)
        view = view_of(request, oid)
        key = industry_of(industry)
        action = guard(lambda: act.get_action(key, action_id))
        return guard(lambda: act.list_options(layer, view, action, limit=limit))

    @app.post("/api/onto/{oid}/actions/{action_id}/dry-run")
    def actions_dry_run(oid: str, action_id: str, request: Request, body: RunBody):
        layer = layer_of(request)
        view = view_of(request, oid)
        key = industry_of(body.industry)
        return guard(lambda: act.dry_run(
            layer, view, oid, key, action_id, body.record_id, body.person_id))

    @app.post("/api/onto/{oid}/actions/{action_id}/run")
    def actions_run(oid: str, action_id: str, request: Request, body: RunBody):
        layer = layer_of(request)
        view = view_of(request, oid)
        key = industry_of(body.industry)
        return guard(lambda: act.run(
            layer, view, oid, key, action_id, body.record_id, body.person_id))

    @app.get("/api/onto/{oid}/approvals")
    def approvals_list(oid: str, request: Request, role: str | None = None,
                       person_id: str | None = None):
        g = layer_of(request).graph
        guard(lambda: reg.get(g, oid))
        return guard(lambda: act.list_approvals(g, oid, role=role, mine=person_id))

    @app.post("/api/onto/{oid}/approvals/{approval_id}/decide")
    def approvals_decide(oid: str, approval_id: str, request: Request, body: DecideBody):
        layer = layer_of(request)
        view = view_of(request, oid)
        return guard(lambda: act.decide_approval(
            layer, view, oid, approval_id, body.person_id,
            body.decision, note=body.note))
