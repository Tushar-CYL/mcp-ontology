"""REST API for the governed knowledge foundation (``/api/knowledge/...``).

The reusable Domain and Process ontology layers (the manager's layers 2 and 3):
embedded, team-editable knowledge shared across every ontology in a subdomain.
These routes let a team read, add, edit, review and approve that knowledge.

    GET    /api/knowledge/foundation                      repositories + per-layer counts
    POST   /api/knowledge/foundation/{repo}/seed          load the shipped seed (idempotent)
    GET    /api/knowledge/foundation/{repo}               both layers + the process flow
    GET    /api/knowledge/foundation/{repo}/{layer}       items in a layer (filter by status)
    POST   /api/knowledge/foundation/{repo}/{layer}       add an item (Draft)
    PUT    /api/knowledge/foundation/{repo}/{layer}/{cid}  edit an item
    POST   /api/knowledge/foundation/{repo}/{layer}/{cid}/status  move it along the lifecycle
    DELETE /api/knowledge/foundation/{repo}/{layer}/{cid}  remove it
    GET    /api/knowledge/foundation/{repo}/audit         the decision trail

``layer`` in the path is ``domain`` or ``process``.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from pydantic import BaseModel, Field

from knowledge import domain, process, store

_LAYERS = {"domain": ("DOMAIN", domain), "process": ("PROCESS", process)}


class ItemCreate(BaseModel):
    id: str = Field(..., min_length=1, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    provenance: list[str] = Field(default_factory=list)
    relationships: list[dict] = Field(default_factory=list)
    status: str = "Draft"
    confidence: float = Field(1.0, ge=0.0, le=1.0)
    owner: str = ""
    by: str = Field("you", max_length=120)


class ItemUpdate(BaseModel):
    payload: dict[str, Any] | None = None
    provenance: list[str] | None = None
    relationships: list[dict] | None = None
    confidence: float | None = Field(None, ge=0.0, le=1.0)
    owner: str | None = None
    add_provenance: str | None = None
    by: str = Field("you", max_length=120)
    note: str = Field("", max_length=1000)


class StatusBody(BaseModel):
    status: str = Field(..., min_length=1, max_length=40)
    by: str = Field("you", max_length=120)
    note: str = Field("", max_length=1000)


class IngestBody(BaseModel):
    path: str = Field(..., min_length=1, max_length=4000)
    layer: str = "domain"
    by: str = Field("you", max_length=120)


class PublishBody(BaseModel):
    by: str = Field("you", max_length=120)
    notes: str = Field("", max_length=2000)
    require_valid: bool = True


def register(app, platform, error) -> None:

    def guard(fn):
        try:
            return fn()
        except store.KnowledgeError as exc:
            raise error(400, "BadRequest", str(exc)) from exc
        except KeyError as exc:
            raise error(404, "NotFound", str(exc).strip("'\"")) from exc
        except FileNotFoundError as exc:
            raise error(404, "NotFound", str(exc)) from exc
        except ValueError as exc:
            raise error(400, "BadRequest", str(exc)) from exc

    def graph_of(request):
        return platform(request).layer.graph

    def resolve_layer(layer: str):
        key = (layer or "").strip().lower()
        if key not in _LAYERS:
            raise error(404, "NotFound", f"layer must be 'domain' or 'process'; got {layer!r}")
        return _LAYERS[key]

    @app.get("/api/knowledge/scopes")
    def knowledge_scopes(request: Request):
        """The foundations that can start a domain-aware build, as a scope tree
        (Industry -> Domain -> Function -> Subdomain) with concept/activity counts."""
        from knowledge import retrieve
        return {"scopes": guard(lambda: retrieve.scopes(graph_of(request)))}

    @app.get("/api/knowledge/industries/{name}/process")
    def industry_process_preview(name: str):
        """Shipped Process spine for an industry (cpg / pharma / retail).

        Used on Connect before a build so the user can see and annotate the
        process that will shape the ontology after the data draft.
        """
        from knowledge import chains
        key = (name or "").strip().lower()
        if key not in chains.INDUSTRIES:
            raise error(404, "NotFound", f"unknown industry {name!r}; use cpg, pharma or retail")
        meta, activities = chains.process_seed(key)
        return {"industry": key, "meta": meta, "activities": activities}

    @app.get("/api/onto/{oid}/generate")
    def onto_generate(oid: str, request: Request, repo: str, relevant: bool = False):
        """Domain-aware, three-layer generation for a built ontology.

        Retrieves the trusted Domain + Process knowledge for ``repo`` (narrowed
        to what the data shows when ``relevant=true``), assembles it with the
        built Data ontology, tags every concept with its layer, sources, review
        status and typed relationships, classifies each match, and validates the
        proposal. This is a proposal to review - it writes nothing.
        """
        from ontology import registry as reg
        from ontology import simple
        from knowledge import assemble, retrieve
        g = graph_of(request)
        guard(lambda: reg.get(g, oid))
        view = guard(lambda: simple.view(g, oid))
        names = [t["name"] for t in view.get("things", [])] if relevant else None
        got = guard(lambda: retrieve.retrieve(g, repo, relevant_to=names))
        doc = guard(lambda: assemble.assemble(g, view, got))
        check = assemble.validate(doc)
        return {**doc, "valid": check["ok"], "errors": check["errors"]}

    @app.get("/api/knowledge/foundation")
    def foundation_list(request: Request):
        """Every repository in the governed store, with per-layer counts. If the
        store is empty, the shipped CPG foundation is offered to seed."""
        from knowledge import repository as kr
        g = graph_of(request)
        present = guard(lambda: store.repositories(g))
        shipped = [{"name": n} for n in kr.available()]
        return {"repositories": present, "shipped": shipped}

    @app.post("/api/knowledge/foundation/{repo}/seed")
    def foundation_seed(repo: str, request: Request):
        """Load the shipped Domain and Process seeds for a repository. Safe to
        re-run: a concept a team already edited is left untouched."""
        g = graph_of(request)
        d = guard(lambda: domain.seed(g, repo))
        p = guard(lambda: process.seed(g, repo))
        return {"repo": repo, "domain": d, "process": p}

    @app.get("/api/knowledge/foundation/{repo}")
    def foundation_get(repo: str, request: Request):
        """Both reusable layers for a repository, plus the ordered process flow
        with its rework loops. Seeds on first read so the foundation is ready."""
        g = graph_of(request)
        guard(lambda: domain.ensure_seeded(g, repo))
        guard(lambda: process.ensure_seeded(g, repo))
        label, description = repo, ""
        try:
            from knowledge import repository as kr
            loaded = kr.load(repo)
            label = loaded.subdomain or loaded.domain or repo
            description = loaded.description or ""
        except (FileNotFoundError, KeyError):
            pass
        return {
            "repo": repo,
            "label": label,
            "description": description,
            "domain": guard(lambda: domain.concepts(g, repo)),
            "process": guard(lambda: process.activities(g, repo)),
            "flow": guard(lambda: process.flow(g, repo)),
        }

    @app.post("/api/knowledge/foundation/{repo}/ingest")
    def foundation_ingest(repo: str, request: Request, body: IngestBody):
        """Extract a customer document's terms and stage them as Draft proposals
        (provenance CUSTOMER_PROVIDED, the source document recorded). Reviewed
        and approved through the normal lifecycle before they are trusted."""
        from knowledge import ingest
        from api import paths
        name, _ = resolve_layer(body.layer)
        g = graph_of(request)
        guard(lambda: paths.check(body.path))
        try:
            return ingest.ingest(g, repo, body.path, layer=name, by=body.by)
        except ingest.IngestError as exc:
            raise error(400, "BadRequest", str(exc)) from exc

    @app.get("/api/knowledge/foundation/{repo}/proposals")
    def foundation_proposals(repo: str, request: Request, layer: str = "domain"):
        """The Draft items ingestion has staged for review (with their source document)."""
        from knowledge import ingest
        name, _ = resolve_layer(layer)
        g = graph_of(request)
        return {"repo": repo, "layer": layer,
                "proposals": guard(lambda: ingest.proposals(g, repo, name))}

    @app.get("/api/knowledge/foundation/{repo}/validate")
    def foundation_validate(repo: str, request: Request, layer: str | None = None):
        """Validate a repository's governed knowledge: missing definitions /
        provenance, duplicates, dangling or circular relationships."""
        from knowledge import validate
        name = resolve_layer(layer)[0] if layer else None
        return guard(lambda: validate.validate_repo(graph_of(request), repo, layer=name))

    @app.post("/api/knowledge/foundation/{repo}/publish")
    def foundation_publish(repo: str, request: Request, body: PublishBody):
        """Freeze the repository's approved, validated knowledge as the next
        version. Refuses if validation finds an error (unless overridden)."""
        from knowledge import publish
        return guard(lambda: publish.publish(
            graph_of(request), repo, by=body.by, notes=body.notes,
            require_valid=body.require_valid))

    @app.get("/api/knowledge/foundation/{repo}/versions")
    def foundation_versions(repo: str, request: Request):
        from knowledge import publish
        return {"repo": repo, "versions": guard(lambda: publish.versions(graph_of(request), repo))}

    @app.get("/api/knowledge/foundation/{repo}/versions/{number}")
    def foundation_version(repo: str, number: int, request: Request):
        from knowledge import publish
        return guard(lambda: publish.version(graph_of(request), repo, number))

    @app.get("/api/knowledge/foundation/{repo}/diff")
    def foundation_diff(repo: str, request: Request, a: int, b: int):
        from knowledge import publish
        return guard(lambda: publish.diff(graph_of(request), repo, a, b))

    @app.get("/api/knowledge/foundation/{repo}/audit")
    def foundation_audit(repo: str, request: Request, layer: str | None = None, cid: str | None = None):
        name = None
        if layer is not None:
            name, _ = resolve_layer(layer)
        g = graph_of(request)
        return {"audit": guard(lambda: store.audit(g, repo, layer=name, cid=cid))}

    @app.get("/api/knowledge/foundation/{repo}/{layer}")
    def foundation_layer(repo: str, layer: str, request: Request, status: str | None = None):
        _, mod = resolve_layer(layer)
        g = graph_of(request)
        reader = domain.concepts if mod is domain else process.activities
        return {"repo": repo, "layer": layer,
                "items": guard(lambda: reader(g, repo, status=status))}

    @app.post("/api/knowledge/foundation/{repo}/{layer}")
    def foundation_create(repo: str, layer: str, request: Request, body: ItemCreate):
        name, _ = resolve_layer(layer)
        g = graph_of(request)
        return guard(lambda: store.create(
            g, repo, name, body.id, payload=body.payload,
            provenance=body.provenance or ["HUMAN_CURATED"],
            relationships=body.relationships, status=body.status,
            confidence=body.confidence, owner=body.owner, by=body.by))

    @app.put("/api/knowledge/foundation/{repo}/{layer}/{cid}")
    def foundation_update(repo: str, layer: str, cid: str, request: Request, body: ItemUpdate):
        name, _ = resolve_layer(layer)
        g = graph_of(request)
        return guard(lambda: store.update(
            g, repo, name, cid, by=body.by, payload=body.payload,
            provenance=body.provenance, relationships=body.relationships,
            confidence=body.confidence, owner=body.owner,
            add_provenance=body.add_provenance, note=body.note))

    @app.post("/api/knowledge/foundation/{repo}/{layer}/{cid}/status")
    def foundation_status(repo: str, layer: str, cid: str, request: Request, body: StatusBody):
        name, _ = resolve_layer(layer)
        g = graph_of(request)
        return guard(lambda: store.set_status(
            g, repo, name, cid, body.status, by=body.by, note=body.note))

    @app.delete("/api/knowledge/foundation/{repo}/{layer}/{cid}")
    def foundation_delete(repo: str, layer: str, cid: str, request: Request, by: str = "you"):
        name, _ = resolve_layer(layer)
        g = graph_of(request)
        removed = guard(lambda: store.delete(g, repo, name, cid, by=by))
        if not removed:
            raise error(404, "NotFound", f"no {cid!r} in {repo}/{layer}")
        return {"deleted": cid, "repo": repo, "layer": layer}
