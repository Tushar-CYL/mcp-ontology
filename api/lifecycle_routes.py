"""REST API for the ontology lifecycle and the repository of live ontologies.

Lifecycle (per ontology, access-checked like every ``/api/onto/{id}`` route):

  GET  /api/onto/{id}/lifecycle                  status, who it is with, history, what you may do
  POST /api/onto/{id}/lifecycle/submit           assign a business domain expert to review it
  POST /api/onto/{id}/lifecycle/request-changes  the reviewer sends it back, with a comment
  POST /api/onto/{id}/lifecycle/certify          the reviewer signs it off
  POST /api/onto/{id}/lifecycle/publish          a certified ontology goes live as ontology@vN

Repository (published ontologies are shared with every signed-in person):

  GET  /api/repository                           every live ontology: id, version, certifier, health
  GET  /api/repository/inbox                     waiting for my review / sent back to me
  GET  /api/repository/{id}                      one live ontology: versions, changes, health
  GET  /api/repository/{id}/bundle               a version as one package (zip)

Refresh (keep a live ontology current as its data moves):

  GET  /api/onto/{id}/refresh                    schedule, last check and what it did, data health
  PUT  /api/onto/{id}/refresh                    every N hours + policy (off | notify | auto)
  POST /api/onto/{id}/refresh/run                check the data now (a job)
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from ontology import bundle as bn
from ontology import lifecycle as lc
from ontology import refresh
from ontology import registry as reg


class SubmitBody(BaseModel):
    reviewer: str = Field(..., min_length=3, max_length=200)
    note: str = Field("", max_length=2000)


class NoteBody(BaseModel):
    note: str = Field("", max_length=2000)


class CertifyBody(BaseModel):
    note: str = Field("", max_length=2000)
    acknowledge_conflicts: bool = False


class PublishBody(BaseModel):
    notes: str = Field("", max_length=2000)


class ScheduleBody(BaseModel):
    every_hours: int | None = Field(None, ge=1, le=24 * 366)
    policy: str = Field("notify", pattern="^(off|notify|auto)$")


def register(app, platform, error) -> None:
    from api import auth as api_auth

    def who(request: Request) -> str:
        return api_auth.user_from(request)

    def graph(request: Request):
        return platform(request).layer.graph

    def guard(fn):
        try:
            return fn()
        except PermissionError as exc:
            raise error(403, "Forbidden", str(exc)) from exc
        except KeyError as exc:
            raise error(404, "NotFound", str(exc).strip("'\"")) from exc
        except ValueError as exc:                    # includes LifecycleError
            raise error(400, "BadRequest", str(exc)) from exc

    def access(request: Request, oid: str) -> None:
        reg.require_access(graph(request), oid, who(request))

    def view(request: Request, oid: str) -> dict:
        g = graph(request)
        return {**lc.status(g, oid, who(request)), "history": lc.history(g, oid),
                "versions": reg.published_versions(g, oid),
                "health": lc.health(g, oid)}

    # ------------------------------------------------------------- refresh
    @app.get("/api/onto/{oid}/refresh")
    def refresh_get(oid: str, request: Request):
        access(request, oid)
        return guard(lambda: {**refresh.get(graph(request), oid),
                              "health": lc.health(graph(request), oid)})

    @app.put("/api/onto/{oid}/refresh")
    def refresh_put(oid: str, request: Request, body: ScheduleBody):
        access(request, oid)
        return guard(lambda: refresh.set_schedule(graph(request), oid, body.every_hours,
                                                  body.policy, who(request)))

    @app.post("/api/onto/{oid}/refresh/run")
    def refresh_run(oid: str, request: Request):
        """Check the data now (a job): rebuild into a draft if it changed."""
        access(request, oid)
        guard(lambda: reg.get(graph(request), oid))
        state = platform(request)
        from api.onto_routes import ai_client
        by = who(request)
        pol = refresh.get(graph(request), oid)["policy"]
        job = state.start_job(
            lambda say: refresh.refresh(state.layer, oid, by=by or "scheduler",
                                        policy=None if pol == "off" else pol,
                                        client=ai_client(), progress=say),
            label=f"refresh {oid}")
        return JSONResponse(status_code=202, content={"job_id": job, "status": "running"})

    # ----------------------------------------------------------- lifecycle
    @app.get("/api/onto/{oid}/lifecycle")
    def lifecycle_get(oid: str, request: Request):
        access(request, oid)
        return guard(lambda: view(request, oid))

    @app.post("/api/onto/{oid}/lifecycle/submit")
    def lifecycle_submit(oid: str, request: Request, body: SubmitBody):
        access(request, oid)
        guard(lambda: lc.submit_for_review(graph(request), oid, who(request),
                                           body.reviewer, body.note))
        return view(request, oid)

    @app.post("/api/onto/{oid}/lifecycle/request-changes")
    def lifecycle_changes(oid: str, request: Request, body: NoteBody):
        access(request, oid)
        guard(lambda: lc.request_changes(graph(request), oid, who(request), body.note))
        return view(request, oid)

    @app.post("/api/onto/{oid}/lifecycle/certify")
    def lifecycle_certify(oid: str, request: Request, body: CertifyBody):
        access(request, oid)
        guard(lambda: lc.certify(graph(request), oid, who(request), body.note,
                                 acknowledge_conflicts=body.acknowledge_conflicts))
        return view(request, oid)

    @app.post("/api/onto/{oid}/lifecycle/publish")
    def lifecycle_publish(oid: str, request: Request, body: PublishBody):
        access(request, oid)
        out = guard(lambda: lc.publish(platform(request).layer, oid, who(request), body.notes))
        return {**view(request, oid), "published": out["ref"]}

    # ---------------------------------------------------------- repository
    @app.get("/api/repository")
    def repository_list(request: Request):
        g = graph(request)
        items = lc.repository(g, who(request))
        return {"ontologies": items, "count": len(items),
                "inbox": lc.inbox(g, who(request))}

    @app.get("/api/repository/inbox")
    def repository_inbox(request: Request):
        return lc.inbox(graph(request), who(request))

    @app.get("/api/repository/{oid}")
    def repository_one(oid: str, request: Request):
        g = graph(request)

        def detail():
            if not reg.published_versions(g, oid):
                raise KeyError(f"no published ontology {oid!r}")
            history = []
            previous = None
            for v in reg.published_versions(g, oid):
                full = reg.version(g, oid, v["version"])
                meta = full.get("meta") or {}
                history.append({
                    "version": v["version"], "ref": lc.ref(oid, v["version"]),
                    "published_at": v["published_at"], "published_by": v["by"],
                    "notes": v["notes"], "certified_by": meta.get("certified_by"),
                    "certified_at": meta.get("certified_at"),
                    "cert_mode": meta.get("cert_mode"),
                    "counts": lc._counts(full["items"]),
                    "diff": reg.diff(g, oid, previous, v["version"]) if previous else None})
                previous = v["version"]
            item = next((r for r in lc.repository(g, who(request)) if r["id"] == oid), None)
            return {**(item or {}), "history": list(reversed(history)),
                    "status_detail": lc.status(g, oid, who(request))}
        return guard(detail)

    @app.get("/api/repository/{oid}/bundle")
    def repository_bundle(oid: str, request: Request, version: int | None = None,
                          graph_files: bool = False):
        path = guard(lambda: bn.build_bundle(platform(request).layer, oid,
                                             version=version, include_graph=graph_files))
        import shutil
        return FileResponse(
            path, media_type="application/zip", filename=path.name,
            background=BackgroundTask(shutil.rmtree, path.parent, ignore_errors=True))
