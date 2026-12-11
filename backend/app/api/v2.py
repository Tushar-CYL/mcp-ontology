"""Chat v2 (SSE) and report routes. The original POST /api/chat/{oid} is unchanged."""

from __future__ import annotations

import json

from fastapi import Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from backend.app import config
from backend.app.mcp import context as scope
from backend.app.mcp.servers import SERVERS, call_tool


class ChatBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    role: str = "manager"
    user_id: str = "anonymous"


class ReportBody(BaseModel):
    blueprint_id: str
    role: str = "manager"
    user_id: str = "anonymous"


class ReportGenBody(BaseModel):
    requirement: str = Field("", max_length=2000)
    title: str = ""
    metrics: list[str] = Field(default_factory=list)
    detail: str = "detailed analytical report"
    ontology: str = "cpg"
    user_id: str = "anonymous"


class SourceConnectBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=4000)
    name: str = Field(..., min_length=1, max_length=120)


class ReportExportBody(BaseModel):
    report: dict
    charts: list[dict] = Field(default_factory=list)


class PatchBody(BaseModel):
    scope: str
    text: str = ""
    role: str = "manager"


class InstructBody(BaseModel):
    text: str = ""
    role: str = "manager"


class ApproveBody(BaseModel):
    role: str = "reviewer"


def register(app, platform) -> None:
    @app.get("/api/mcp/{server}")
    def mcp_list(server: str):
        tools = SERVERS.get(server)
        if tools is None:
            return JSONResponse({"ok": False, "error": "unknown server"}, status_code=404)
        return {"server": server, "tools": sorted(tools)}

    @app.post("/mcp/{server}")
    def mcp_call(server: str, request: Request, body: dict):
        name = ((body.get("params") or {}).get("name")) or body.get("name")
        args = ((body.get("params") or {}).get("arguments")) or body.get("arguments") or {}
        oid = args.pop("ontology", None) or "cpg"
        tokens = scope.bind(platform(request).layer, oid)
        try:
            result = call_tool(server, name, args)
        finally:
            scope.reset(tokens)
        return result

    @app.post("/api/chat/{oid}/v2")
    def chat_v2(oid: str, request: Request, body: ChatBody):
        if not config.CHAT_V2_ENABLED:
            return JSONResponse({"error": "chat.v2.enabled is off"}, status_code=404)

        def stream():
            from backend.app.ingest.from_graph import ensure_metrics
            from backend.app.supervisor.run import iter_events
            layer = platform(request).layer
            if ensure_metrics(layer, oid):
                yield f"data: {json.dumps({'type': 'status', 'text': 'Built metrics for this dataset…'})}\n\n"
            for event in iter_events(
                layer, oid, body.question,
                role=body.role, user_id=body.user_id,
            ):
                yield f"data: {json.dumps(event, default=str)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/api/chat/{oid}/starters")
    def chat_starters(oid: str, request: Request):
        """Suggested questions built from this dataset's classes and metrics."""
        from backend.app.ingest.from_graph import ensure_metrics
        from backend.app.supervisor.starters import starters
        ensure_metrics(platform(request).layer, oid)
        return {"starters": starters(oid)}

    @app.post("/api/chat/{oid}/layers")
    def chat_layers(oid: str, request: Request, body: ChatBody):
        """The 3-layer chat (Ontology + Semantic + Context): same engine as Chat
        with Data, but it answers from the layers and never builds a report."""
        if not config.CHAT_V2_ENABLED:
            return JSONResponse({"error": "chat.v2.enabled is off"}, status_code=404)

        def stream():
            from backend.app.ingest.from_graph import ensure_metrics
            from backend.app.supervisor.run import iter_events
            layer = platform(request).layer
            ensure_metrics(layer, oid)
            for event in iter_events(
                layer, oid, body.question,
                role=body.role, user_id=body.user_id, layers_only=True,
            ):
                yield f"data: {json.dumps(event, default=str)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/api/prompts")
    def prompts(role: str = "manager"):
        from backend.app.reports.service import list_blueprints
        cards = []
        for item in list_blueprints():
            cards.append({
                "title": item.get("title"),
                "blueprint_id": item.get("report_id"),
                "audience": item.get("audience") or "manager",
                "surface": "report",
                "as_of": "loaded",
                "description": item.get("title"),
            })
        return {"role": role, "prompts": cards}

    @app.post("/api/reports")
    def create(body: ReportBody):
        from backend.app.reports.service import create_report
        return create_report(body.blueprint_id, role=body.role, created_by=body.user_id, trace_id="api")

    @app.get("/api/reports/requirements")
    def report_requirements(request: Request, ontology: str = "cpg"):
        """Metrics, dimensions and chart types the report modal can offer."""
        from backend.app.ingest.from_graph import build_error, ensure_metrics
        from backend.app.reports.dynamic import requirements
        ensure_metrics(platform(request).layer, ontology)
        return {**requirements(ontology), "build_error": build_error(ontology)}

    @app.get("/api/reports/suggestions")
    def report_suggestions_ep(request: Request, ontology: str = "cpg"):
        """3–4 ready-to-run report ideas built from this dataset."""
        import threading
        from backend.app.ingest.from_graph import build_error, ensure_metrics, has_metrics
        from backend.app.reports.dynamic import report_suggestions
        layer = platform(request).layer
        if has_metrics(ontology):
            ensure_metrics(layer, ontology)  # cheap backfill path
            err = build_error(ontology)
            return {
                "suggestions": report_suggestions(ontology),
                "build_error": None if err == "preparing" else err,
                "preparing": False,
            }
        # First open: prepare metrics in the background so the modal stays responsive.
        def _warm() -> None:
            ensure_metrics(layer, ontology)
        threading.Thread(target=_warm, name=f"metrics-warm-{ontology}", daemon=True).start()
        err = build_error(ontology)
        preparing = (err in (None, "preparing")) or (err or "").startswith("Preparing")
        return {
            "suggestions": [],
            "build_error": None if preparing else err,
            "preparing": True,
            "status": "Metrics are being prepared for this dataset…",
        }

    @app.post("/api/reports/plan")
    def report_plan(body: ReportGenBody):
        from backend.app.reports.dynamic import plan
        return plan(body.requirement, metrics=body.metrics or None,
                    detail=body.detail, ontology=body.ontology)

    @app.get("/api/data-sources")
    def sources_list():
        from backend.app.ingest.pipeline import list_sources
        return {"sources": list_sources()}

    @app.post("/api/data-sources/connect")
    def sources_connect(body: SourceConnectBody, request: Request):
        """Load a folder of CSVs into Postgres and auto-build its ontology +
        metrics, so chat and reports work on it immediately."""
        from backend.app import config as cfg
        from backend.app.ingest.pipeline import connect_source
        try:
            if hasattr(request.app.state, "platform"):
                from api import paths
                paths.check(body.path)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": str(exc)[:200]}, status_code=400)
        try:
            return connect_source(body.path, body.name)
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": str(exc)[:240]}, status_code=400)

    @app.delete("/api/data-sources/{name}")
    def sources_disconnect(name: str):
        from backend.app.ingest.pipeline import disconnect_source
        return disconnect_source(name)

    @app.post("/api/reports/generate")
    def report_generate(body: ReportGenBody, request: Request):
        """Generate a dynamic report from a requirement and the real dataset."""
        from backend.app.ingest.from_graph import build_error, ensure_metrics, has_metrics
        from backend.app.reports.dynamic import generate
        ensure_metrics(platform(request).layer, body.ontology)
        if not has_metrics(body.ontology):
            err = build_error(body.ontology)
            if err == "preparing" or not err:
                return JSONResponse(
                    {"error": "Metrics are still being prepared for this dataset. Try again in a moment.",
                     "type": "metrics_preparing", "preparing": True},
                    status_code=409,
                )
            return JSONResponse({"error": err, "type": "metrics_unavailable"},
                                status_code=409)
        return generate(body.requirement, title=body.title or None,
                        metrics=body.metrics or None, created_by=body.user_id,
                        detail=body.detail, ontology=body.ontology)

    @app.post("/api/reports/export-xlsx")
    def report_export_xlsx(body: ReportExportBody):
        """An .xlsx that mirrors the report: overview, summary, KPIs, the chart
        images, data tables and insights."""
        from backend.app.reports.export_rich import to_xlsx_rich
        data = to_xlsx_rich(body.report, body.charts)
        name = (body.report.get("title") or "report").replace(" ", "_")[:60]
        return Response(
            data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
        )

    @app.get("/api/reports/{report_id}")
    def read(report_id: str):
        from backend.app.reports.service import get_report
        found = get_report(report_id)
        if not found:
            return JSONResponse({"error": "not found"}, status_code=404)
        return found

    @app.post("/api/reports/{report_id}/approve")
    def approve(report_id: str, body: ApproveBody):
        from backend.app.reports.service import approve as do_approve
        try:
            return do_approve(report_id, body.role)
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except KeyError:
            return JSONResponse({"error": "not found"}, status_code=404)

    @app.post("/api/reports/{report_id}/instruct")
    def instruct(report_id: str, body: InstructBody):
        if not config.REPORT_PATCH:
            return JSONResponse({"error": "report.patch is off"}, status_code=404)
        from backend.app.reports.service import instruct as do_instruct
        try:
            return do_instruct(report_id, body.text, body.role)
        except KeyError:
            return JSONResponse({"error": "not found"}, status_code=404)

    @app.post("/api/reports/{report_id}/patch")
    def patch(report_id: str, body: PatchBody):
        if not config.REPORT_PATCH:
            return JSONResponse({"error": "report.patch is off"}, status_code=404)
        from backend.app.reports.service import patch as do_patch
        try:
            return do_patch(report_id, scope=body.scope, text=body.text, role=body.role)
        except KeyError:
            return JSONResponse({"error": "not found"}, status_code=404)

    @app.get("/api/reports/{report_id}/export.xlsx")
    def export_xlsx(report_id: str):
        if not config.REPORT_EXPORT_XLSX:
            return JSONResponse({"error": "report.export.xlsx is off"}, status_code=404)
        from backend.app.reports.export_xlsx import to_xlsx
        from backend.app.reports.service import get_report
        found = get_report(report_id)
        if not found:
            return JSONResponse({"error": "not found"}, status_code=404)
        if found.get("audience") == "director" and found.get("approval_state") != "approved":
            return JSONResponse({"error": "director reports export only after approval"}, status_code=403)
        data = to_xlsx(found)
        return Response(
            data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="report.xlsx"'},
        )

    @app.get("/api/reports/{report_id}/export.zip")
    def export_zip(report_id: str):
        from backend.app.reports.export_csv import to_zip
        from backend.app.reports.service import get_report
        found = get_report(report_id)
        if not found:
            return JSONResponse({"error": "not found"}, status_code=404)
        if found.get("audience") == "director" and found.get("approval_state") != "approved":
            return JSONResponse({"error": "director reports export only after approval"}, status_code=403)
        return Response(
            to_zip(found),
            media_type="application/zip",
            headers={"Content-Disposition": 'attachment; filename="report-csv.zip"'},
        )
