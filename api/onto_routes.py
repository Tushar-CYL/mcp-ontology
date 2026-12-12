"""REST API for the simple ontology flow (``/api/onto/...``).

Three screens, three groups of routes:

1. Connect   POST /api/onto/build        data (+ metadata) -> ontology (a job)
2. Ontology  GET  /api/onto/{id}          things, fields, links in plain words
             POST /api/onto/{id}/context  a person's note, applied
             PUT  /api/onto/{id}/fields   / things: direct corrections
3. Use it    GET  /api/onto/{id}/nexus    flat tables for Nexus / Excel (JSON)
             GET  /api/onto/{id}/excel    the same as an .xlsx workbook
             GET  /api/onto/{id}/contract the ontology as Strata Model v1 JSON (open format)
             GET  /api/onto/{id}/use      every way to consume it, with links

Everything published is also served to agents over MCP (``get_ontology``).
"""

from __future__ import annotations

from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from ontology import meaning as mn
from ontology import metadata as md
from ontology import registry as reg
from ontology import simple


def ai_client():
    """The configured model; offline (mock) when no endpoint/key is set.
    Tests replace this function."""
    from agent.llm import EYQClient
    return EYQClient()


class PathSource(BaseModel):
    path: str
    name: str | None = None


class BuildRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    sources: list[str] = Field(default_factory=list)
    paths: list[PathSource] = Field(default_factory=list)
    metadata: list[str] = Field(default_factory=list)
    domain: str = ""
    problem: str = ""
    # data: build from the data (AI names, checked); model: use the metadata
    # file exactly; keys: names from columns and declared keys, no AI.
    mode: Literal["data", "model", "keys"] = "data"
    # An optional reference terminology repository (e.g. "cpg_personal_care"):
    # a thing it recognises gets the approved industry definition, marked standard.
    repository: str | None = None
    # The customer's own glossary (plain text): their definitions override the
    # generic industry ones and are marked "customer".
    customer_glossary: str | None = None
    # How this organisation works (plain text process notes). Overrides industry
    # Process seed wording and remaps Data things onto activities after build.
    customer_process: str | None = None
    # Optional local paths to process docs (.md / .txt / .csv / .yaml) concatenated
    # with customer_process.
    process_paths: list[str] = Field(default_factory=list)
    # Warehouse / BI query history (pasted text) used to propose joins + SQL measures.
    query_history: str | None = None
    # Local paths to .sql / .log / .json query-history exports.
    query_history_paths: list[str] = Field(default_factory=list)


class GlossaryBody(BaseModel):
    text: str = Field(..., min_length=1, max_length=200_000)


class CertifyThingBody(BaseModel):
    key: str = Field(..., min_length=1, max_length=200)
    by: str = Field("you", max_length=120)
    note: str = Field("", max_length=500)
    certify: bool = True


class CertifyFieldBody(BaseModel):
    key: str = Field(..., min_length=1, max_length=500)
    by: str = Field("you", max_length=120)
    note: str = Field("", max_length=500)
    certify: bool = True


class SqlAttrBody(BaseModel):
    thing: str = Field(..., min_length=1, max_length=200)
    name: str = Field(..., min_length=1, max_length=120)
    expression: str = Field(..., min_length=1, max_length=20_000)
    description: str = Field("", max_length=800)
    by: str = Field("you", max_length=120)
    certify: bool = False


class SqlAttrValidateBody(BaseModel):
    expression: str = Field(..., min_length=1, max_length=20_000)
    thing: str | None = None


class CertifySqlBody(BaseModel):
    by: str = Field("you", max_length=120)
    note: str = Field("", max_length=500)


class InterfaceCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field("", max_length=2000)
    properties: list = Field(default_factory=list)
    required_links: list[str] = Field(default_factory=list)


class InterfaceUpdateBody(BaseModel):
    description: str | None = Field(None, max_length=2000)
    properties: list | None = None
    required_links: list[str] | None = None


class InterfaceLockBody(BaseModel):
    locked: bool = True


class InterfaceImplementBody(BaseModel):
    thing: str = Field(..., min_length=1, max_length=200)
    interface: str = Field(..., min_length=1, max_length=200)


class DryApplyBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    things: list[str] = Field(..., min_length=2)
    properties: list = Field(default_factory=list)


class ContextRequest(BaseModel):
    text: str = Field(..., max_length=4000)
    by: str = "you"


class FieldEdit(BaseModel):
    key: str
    label: str | None = None
    meaning: str | None = None
    role: str | None = None
    unit: str | None = None
    by: str = "you"


class ThingEdit(BaseModel):
    key: str
    name: str | None = None
    description: str | None = None
    name_field: str | None = None
    by: str = "you"


class MetadataRequest(BaseModel):
    path: str


class ReviewRequest(BaseModel):
    targets: list[str] = Field(default_factory=list, max_length=500)
    decision: Literal["approved", "rejected"]
    thing: str | None = Field(None, max_length=200)
    note: str = Field("", max_length=1000)
    by: str = Field("you", max_length=120)


class UndoRequest(BaseModel):
    target: str = Field(..., min_length=1, max_length=500)
    by: str = Field("you", max_length=120)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    max_rows: int = Field(50, ge=1, le=500)
    version: int | None = None


def register(app, platform, error) -> None:
    from api import auth as api_auth

    def guard(fn):
        from agent.llm import AgentLLMError
        try:
            return fn()
        except AgentLLMError as exc:
            if exc.rate_limited:
                raise error(503, "AIBusy", "The AI service is busy right now (too many "
                            "requests). Wait a minute and try again.") from exc
            raise error(502, "AIUnavailable", f"The AI service did not answer: {exc}") from exc
        except PermissionError as exc:
            raise error(403, "Forbidden", str(exc)) from exc
        except KeyError as exc:
            raise error(404, "NotFound", str(exc).strip("'\"")) from exc
        except md.MetadataError as exc:
            raise error(400, "MetadataError", str(exc)) from exc
        except ValueError as exc:
            raise error(400, "BadRequest", str(exc)) from exc

    def ai_status() -> dict:
        client = ai_client()
        return {"configured": not client.mock and mn.ai_enabled(), "model": client.model,
                "samples_per_column": mn.sample_count()}

    def who(request: Request) -> str:
        return api_auth.user_from(request)

    def access(request: Request, oid: str):
        reg.require_access(platform(request).layer.graph, oid, who(request))

    def summary(graph, oid: str) -> dict:
        v = simple.view(graph, oid)
        return {k: v[k] for k in ("id", "name", "domain", "sources", "metadata", "version",
                                  "published_at", "summary", "created_at")}

    def full_view(graph, oid: str) -> dict:
        """What the screen needs after any change: the view plus AI status and
        the role list (every response that returns the ontology uses this)."""
        return {**simple.view(graph, oid), "ai": ai_status(), "roles": mn.ROLES}

    @app.get("/api/onto")
    def onto_list(request: Request):
        g = platform(request).layer.graph
        rows = reg.list_ontologies(g, owner_email=who(request) or None)
        return {"ontologies": [summary(g, o["id"]) for o in rows],
                "ai": ai_status(), "roles": mn.ROLES}

    @app.post("/api/onto/build")
    def onto_build(request: Request, body: BuildRequest):
        state = platform(request)
        owner = who(request)
        if not body.sources and not body.paths and not body.metadata:
            raise error(400, "BadRequest", "connect at least one data source or give a "
                        "semantic model / data dictionary")
        if body.mode == "model" and not body.metadata:
            raise error(400, "BadRequest", "to use your ontology exactly, add its file "
                        "(Strata Model JSON, Ossie YAML, dbt schema.yml or a data dictionary)")
        loaded = set(state.layer.graph.source_ids())
        missing = [x for x in body.sources if x not in loaded]
        if missing:
            raise error(400, "BadRequest", "these sources are not loaded: "
                        + ", ".join(missing))
        from api import paths
        for item in body.paths:                    # STRATA_DATA_ROOTS, when set
            guard(lambda: paths.check(item.path))
        for path in body.metadata:                 # fail fast, before any job
            guard(lambda: paths.check(path))
            guard(lambda: md.parse(path))

        def work(say):
            sources = list(body.sources)
            for item in body.paths:
                say(f"Connecting {item.path}")
                loaded = state.add_source(item.path, item.name, progress=say)
                sources.append(loaded["id"])
            for path in body.process_paths:
                guard(lambda p=path: paths.check(p))
            for path in body.query_history_paths:
                guard(lambda p=path: paths.check(p))
            return simple.create_and_build(
                state.layer, body.name, sources, metadata=body.metadata,
                domain=body.domain, problem=body.problem, client=ai_client(),
                progress=say, mode=body.mode, repository=body.repository,
                customer_glossary=body.customer_glossary,
                customer_process=body.customer_process,
                process_paths=body.process_paths,
                query_history=body.query_history,
                query_history_paths=body.query_history_paths,
                owner_email=owner)

        job_id = state.start_job(work, label="build ontology")
        return JSONResponse(status_code=202, content={"job_id": job_id,
                                                      "status": "running"})

    @app.get("/api/knowledge/repositories")
    def knowledge_repositories():
        """The reference terminology repositories available at ontology
        creation, so the UI can offer a domain/function/subdomain to start from."""
        from knowledge import repository as kr
        out = []
        for name in kr.available():
            r = kr.load(name)
            out.append({"name": name, "domain": r.domain, "function": r.function,
                        "subdomain": r.subdomain, "version": r.version,
                        "concepts": len(r.all()), "description": r.description})
        return {"repositories": out}

    @app.get("/api/knowledge/{oid}/alignment")
    def knowledge_alignment(oid: str, request: Request):
        """How well a built ontology fits the industry reference model it was
        started from: standard relationships present vs expected, and a fit %."""
        from knowledge import alignment, repository as kr
        access(request, oid)
        g = platform(request).layer.graph
        item = reg.get_item(g, oid, "meaning", "knowledge:repository", missing_ok=True)
        name = (item or {"payload": {}})["payload"].get("name")
        if not name:
            return {"repository": None, "repository_key": None, "fit_pct": None,
                    "concepts_matched": 0, "links_expected": 0, "links_present": 0,
                    "links_missing": []}
        return guard(lambda: alignment.align(simple.view(g, oid), kr.load(name)))

    @app.get("/api/onto/{oid}/glossary")
    def onto_glossary_get(oid: str, request: Request):
        from knowledge import customer as kc
        access(request, oid)
        g = platform(request).layer.graph
        return {"terms": guard(lambda: kc.load(g, oid).all())}

    @app.post("/api/onto/{oid}/glossary")
    def onto_glossary(oid: str, request: Request, body: GlossaryBody):
        """Upload the customer's glossary for an existing ontology and rebuild so
        their definitions take effect (marked 'customer')."""
        access(request, oid)
        state = platform(request)
        from knowledge import customer as kc
        terms = kc.parse_glossary(body.text)
        n = guard(lambda: kc.store(state.layer.graph, oid, terms, by="you"))

        def work(say):
            return simple.build(state.layer, oid, client=ai_client(), progress=say)

        job_id = state.start_job(work, label="apply glossary")
        return JSONResponse(status_code=202,
                            content={"terms": n, "job_id": job_id, "status": "running"})

    @app.get("/api/onto/{oid}")
    def onto_view(oid: str, request: Request):
        access(request, oid)
        g = platform(request).layer.graph
        return guard(lambda: full_view(g, oid))

    @app.post("/api/onto/{oid}/rebuild")
    def onto_rebuild(oid: str, request: Request):
        access(request, oid)
        state = platform(request)
        guard(lambda: reg.get(state.layer.graph, oid))
        job_id = state.start_job(
            lambda say: simple.build(state.layer, oid, client=ai_client(), progress=say),
            label=f"rebuild {oid}")
        return JSONResponse(status_code=202, content={"job_id": job_id,
                                                      "status": "running"})

    @app.post("/api/onto/{oid}/metadata")
    def onto_metadata(oid: str, request: Request, body: MetadataRequest):
        access(request, oid)
        state = platform(request)
        guard(lambda: reg.get(state.layer.graph, oid))
        from api import paths
        guard(lambda: paths.check(body.path))
        meta = guard(lambda: simple.add_metadata(state.layer.graph, oid, body.path))
        job_id = state.start_job(
            lambda say: simple.build(state.layer, oid, client=ai_client(), progress=say),
            label=f"rebuild {oid}")
        return JSONResponse(status_code=202, content={
            "job_id": job_id, "status": "running", "file": meta["file"],
            "tables": len(meta["tables"])})

    @app.post("/api/onto/{oid}/context")
    def onto_context(oid: str, request: Request, body: ContextRequest):
        access(request, oid)
        layer = platform(request).layer
        out = guard(lambda: simple.add_context(layer, oid, body.text, client=ai_client(),
                                               by=body.by or "you"))
        return {**out, "ontology": full_view(layer.graph, oid)}

    @app.get("/api/onto/{oid}/review")
    def onto_review(oid: str, request: Request):
        """Review by exception: only what the data could not settle, ranked."""
        from ontology import review
        access(request, oid)
        return guard(lambda: review.queue(platform(request).layer.graph, oid))

    @app.post("/api/onto/{oid}/review")
    def onto_review_decide(oid: str, request: Request, body: ReviewRequest):
        from ontology import review
        access(request, oid)
        layer = platform(request).layer
        out = guard(lambda: review.decide(layer, oid, body.targets, body.decision,
                                          by=body.by or "you", thing=body.thing, note=body.note))
        return {**out, "ontology": full_view(layer.graph, oid)}

    @app.post("/api/onto/{oid}/review/undo")
    def onto_review_undo(oid: str, request: Request, body: UndoRequest):
        from ontology import review
        access(request, oid)
        layer = platform(request).layer
        out = guard(lambda: review.undo(layer, oid, body.target, by=body.by or "you"))
        return {**out, "ontology": full_view(layer.graph, oid)}

    @app.get("/api/onto/{oid}/suggest")
    def onto_suggest(oid: str, request: Request, kind: str = "note", ai: bool = True):
        """Suggestions from this data for every layer: note (Add context),
        ask (questions), metric (define in words), search (values to find).
        `ai=false` returns the data's own suggestions at once; with the AI
        they are picked and completed, and cached until the ontology changes."""
        from ontology import suggest
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: reg.get(layer.graph, oid))
        return guard(lambda: suggest.suggest(layer, oid, kind, client=ai_client() if ai else None))

    @app.put("/api/onto/{oid}/fields")
    def onto_field(oid: str, request: Request, body: FieldEdit):
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: simple.edit_field(layer, oid, body.key, by=body.by or "you",
                                        label=body.label, meaning=body.meaning,
                                        role=body.role, unit=body.unit))
        return full_view(layer.graph, oid)

    @app.post("/api/onto/{oid}/fields/certify")
    def onto_certify_field(oid: str, request: Request, body: CertifyFieldBody):
        """Mark a column attribute as certified (person reviewed its meaning)."""
        from ontology import rbac
        from ontology import term_attrs as ta
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: rbac.require(layer.graph, oid, who(request), "certify_term"))
        if body.certify:
            guard(lambda: ta.certify_field(layer, oid, body.key, by=body.by or who(request) or "you",
                                           note=body.note or ""))
        else:
            guard(lambda: ta.uncertify_field(layer, oid, body.key, by=body.by or who(request) or "you"))
        return full_view(layer.graph, oid)

    @app.put("/api/onto/{oid}/things")
    def onto_thing(oid: str, request: Request, body: ThingEdit):
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: simple.edit_thing(layer, oid, body.key, by=body.by or "you",
                                        name=body.name, description=body.description,
                                        name_field=body.name_field))
        return full_view(layer.graph, oid)

    @app.post("/api/onto/{oid}/things/certify")
    def onto_certify_thing(oid: str, request: Request, body: CertifyThingBody):
        """Mark a Data thing as certified (reviewed) for agents and Ask."""
        from ontology import rbac
        from ontology import term_attrs as ta
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: rbac.require(layer.graph, oid, who(request), "certify_term"))
        if body.certify:
            guard(lambda: ta.certify_thing(layer, oid, body.key, by=body.by or who(request) or "you",
                                           note=body.note or ""))
        else:
            guard(lambda: ta.uncertify_thing(layer, oid, body.key, by=body.by or who(request) or "you"))
        return full_view(layer.graph, oid)

    @app.get("/api/onto/{oid}/sql-attributes")
    def onto_sql_attrs(oid: str, request: Request, thing: str | None = None):
        from ontology import term_attrs as ta
        access(request, oid)
        return {"items": guard(lambda: ta.list_sql_attrs(
            platform(request).layer.graph, oid, concept=thing))}

    @app.post("/api/onto/{oid}/sql-attributes/validate")
    def onto_sql_validate(oid: str, request: Request, body: SqlAttrValidateBody):
        from ontology import term_attrs as ta
        access(request, oid)
        return guard(lambda: ta.validate_sql_attr(
            platform(request).layer, oid, body.expression, concept=body.thing))

    @app.post("/api/onto/{oid}/sql-attributes")
    def onto_sql_create(oid: str, request: Request, body: SqlAttrBody):
        from ontology import term_attrs as ta
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: ta.upsert_sql_attr(
            layer, oid, concept=body.thing, name=body.name,
            expression=body.expression, description=body.description,
            by=body.by or "you", certify=body.certify))
        return full_view(layer.graph, oid)

    @app.post("/api/onto/{oid}/sql-attributes/{attr_key:path}/certify")
    def onto_sql_certify(oid: str, attr_key: str, request: Request, body: CertifySqlBody):
        from ontology import rbac
        from ontology import term_attrs as ta
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: rbac.require(layer.graph, oid, who(request), "certify_term"))
        guard(lambda: ta.certify_sql_attr(layer, oid, attr_key, by=body.by or who(request) or "you",
                                          note=body.note or ""))
        return full_view(layer.graph, oid)

    @app.delete("/api/onto/{oid}/sql-attributes/{attr_key:path}")
    def onto_sql_delete(oid: str, attr_key: str, request: Request):
        from ontology import term_attrs as ta
        access(request, oid)
        layer = platform(request).layer
        guard(lambda: ta.delete_sql_attr(layer, oid, attr_key, by="you"))
        return full_view(layer.graph, oid)

    @app.get("/api/onto/{oid}/interfaces")
    def onto_interfaces_list(oid: str, request: Request):
        from ontology import interfaces as ifaces
        access(request, oid)
        g = platform(request).layer.graph
        return {"interfaces": guard(lambda: ifaces.list_interfaces(g, oid))}

    @app.post("/api/onto/{oid}/interfaces")
    def onto_interfaces_create(oid: str, request: Request, body: InterfaceCreateBody):
        from ontology import interfaces as ifaces
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "edit"))
        guard(lambda: ifaces.create(
            layer.graph, oid, body.name, description=body.description,
            properties=body.properties, required_links=body.required_links, by=by))
        return full_view(layer.graph, oid)

    @app.put("/api/onto/{oid}/interfaces/{key}")
    def onto_interfaces_update(oid: str, key: str, request: Request, body: InterfaceUpdateBody):
        from ontology import interfaces as ifaces
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "edit"))
        guard(lambda: ifaces.update(
            layer.graph, oid, key, description=body.description,
            properties=body.properties, required_links=body.required_links, by=by))
        return full_view(layer.graph, oid)

    @app.post("/api/onto/{oid}/interfaces/{key}/lock")
    def onto_interfaces_lock(oid: str, key: str, request: Request, body: InterfaceLockBody):
        from ontology import interfaces as ifaces
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "certify"))
        guard(lambda: ifaces.set_locked(layer.graph, oid, key, body.locked, by=by))
        return full_view(layer.graph, oid)

    @app.delete("/api/onto/{oid}/interfaces/{key}")
    def onto_interfaces_delete(oid: str, key: str, request: Request):
        from ontology import interfaces as ifaces
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "edit"))
        guard(lambda: ifaces.delete(layer.graph, oid, key, by=by))
        return full_view(layer.graph, oid)

    @app.post("/api/onto/{oid}/interfaces/implement")
    def onto_interfaces_implement(oid: str, request: Request, body: InterfaceImplementBody):
        from ontology import interfaces as ifaces
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "edit"))
        guard(lambda: ifaces.implement(
            layer.graph, oid, body.thing, body.interface, by=by))
        return full_view(layer.graph, oid)

    @app.delete("/api/onto/{oid}/interfaces/implement")
    def onto_interfaces_unimplement(oid: str, request: Request,
                                    thing: str, interface: str):
        from ontology import interfaces as ifaces
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "edit"))
        guard(lambda: ifaces.remove_implement(
            layer.graph, oid, thing, interface, by=by))
        return full_view(layer.graph, oid)

    @app.get("/api/onto/{oid}/dry")
    def onto_dry_suggest(oid: str, request: Request):
        """Near-duplicate things → suggest an interface (rule of three) or merge."""
        from ontology import dry
        access(request, oid)
        g = platform(request).layer.graph
        return {"suggestions": guard(lambda: dry.suggest(g, oid))}

    @app.post("/api/onto/{oid}/dry/apply")
    def onto_dry_apply(oid: str, request: Request, body: DryApplyBody):
        from ontology import dry
        from ontology import rbac
        access(request, oid)
        layer = platform(request).layer
        by = who(request) or "you"
        guard(lambda: rbac.require(layer.graph, oid, who(request), "edit"))
        guard(lambda: dry.apply_interface(
            layer.graph, oid, name=body.name, thing_keys=body.things,
            properties=body.properties, by=by))
        return full_view(layer.graph, oid)

    @app.get("/api/onto/{oid}/things/{key}/name-fields")
    def onto_name_fields(oid: str, key: str, request: Request):
        from ontology import look
        access(request, oid)
        layer = platform(request).layer
        return {"candidates": guard(lambda: look.name_candidates(layer, oid, key))}

    @app.delete("/api/onto/{oid}")
    def onto_delete(oid: str, request: Request):
        access(request, oid)
        guard(lambda: reg.delete_ontology(platform(request).layer.graph, oid))
        return {"deleted": oid}

    @app.post("/api/onto/{oid}/ask")
    def onto_ask(oid: str, request: Request, body: AskRequest):
        """Ontology Ask: this ontology's terms, rules, and catalogue SQL only."""
        from ontology import ask
        access(request, oid)
        layer = platform(request).layer
        return guard(lambda: ask.ask(layer, oid, body.question, client=ai_client(),
                                     version=body.version, max_rows=body.max_rows))

    @app.post("/api/chat/{oid}")
    def global_chat(oid: str, request: Request, body: AskRequest):
        """Global Chat: ontology + knowledge graph + semantic + context."""
        from ontology import chat as onto_chat
        access(request, oid)
        layer = platform(request).layer
        user = who(request) or "anonymous"
        return guard(lambda: onto_chat.chat(layer, oid, body.question, client=ai_client(),
                                            version=body.version, max_rows=body.max_rows,
                                            user_key=user))

    @app.get("/api/onto/{oid}/ossie")
    def onto_ossie(oid: str, request: Request, version: int | None = None):
        from ontology import ossie
        access(request, oid)
        text = guard(lambda: ossie.to_ossie(platform(request).layer.graph, oid, version))
        return Response(text, media_type="application/yaml", headers={
            "Content-Disposition": f'attachment; filename="{oid}.ossie.yaml"'})

    @app.get("/api/onto/{oid}/contract")
    def onto_contract(oid: str, request: Request, version: int | None = None):
        """The ontology as a Strata Model v1 document (docs/spec/strata-model.schema.json):
        give it back as a metadata file to use it exactly, on any copy of the data."""
        from ontology import contract
        access(request, oid)
        doc = guard(lambda: contract.to_contract(platform(request).layer.graph, oid, version))
        return JSONResponse(doc, headers={
            "Content-Disposition": f'attachment; filename="{oid}.strata-model.json"'})

    @app.get("/api/onto/{oid}/nexus")
    def onto_nexus(oid: str, request: Request, version: int | None = None):
        access(request, oid)
        return guard(lambda: simple.for_excel(platform(request).layer.graph, oid, version))

    @app.get("/api/onto/{oid}/excel")
    def onto_excel(oid: str, request: Request, version: int | None = None):
        access(request, oid)
        data = guard(lambda: simple.to_xlsx(platform(request).layer.graph, oid, version))
        return Response(data, media_type="application/vnd.openxmlformats-officedocument."
                        "spreadsheetml.sheet", headers={
                            "Content-Disposition": f'attachment; filename="{oid}-ontology.xlsx"'})

    @app.get("/api/onto/{oid}/use")
    def onto_use(oid: str, request: Request):
        access(request, oid)
        g = platform(request).layer.graph
        v = guard(lambda: simple.view(g, oid))
        base = str(request.base_url).rstrip("/")
        mcp = f"{base}/mcp"
        return {
            "ontology": oid, "version": v["version"],
            "nexus": {"url": f"{base}/api/onto/{oid}/nexus",
                      "excel": f"{base}/api/onto/{oid}/excel",
                      "tables": ["things", "fields", "links", "calculations"],
                      # Excel's own Data > Get Data > From Other Sources > Blank
                      # Query. Reads the live link; refresh = latest version.
                      "power_query": "\n".join([
                          "let",
                          f"    Source = Json.Document(Web.Contents(\"{base}/api/onto/{oid}/nexus\")),",
                          "    Fields = Table.FromRecords(Source[fields])",
                          "in",
                          "    Fields"]),
                      "contract": {
                          "things": ["Thing", "Description", "Records", "Fields", "Tables", "Set by"],
                          "fields": ["Thing", "Field", "Meaning", "Role", "Unit", "Links to", "Column",
                                     "Table", "Type", "Check", "Proof", "Set by", "Confidence"],
                          "links": ["From", "To", "Meaning", "Cardinality", "From column", "To column",
                                    "Match", "Proof"],
                          "calculations": ["Thing", "Calculation", "Formula", "Description"],
                          "ontology": ["id", "name", "version", "published_at", "confirmed_pct",
                                       "fields_checked"]}},
            "agents": {"mcp_url": mcp, "tool": "get_ontology",
                       "arguments": {"ontology": oid},
                       "claude_code": f"claude mcp add --transport http strata {mcp} "
                                      '--header "Authorization: Bearer <YOUR_KEY>"',
                       "keys": "Create a key on the Agents page; a key is scoped to "
                               "sources, so pick the sources of this ontology."},
            "files": {"json": f"{base}/api/onto/{oid}/nexus",
                      "model": f"{base}/api/onto/{oid}/contract",
                      "ossie": f"{base}/api/onto/{oid}/ossie",
                      "owl": f"{base}/api/eo/{oid}/export/turtle",
                      "shacl": f"{base}/api/eo/{oid}/export/shacl",
                      "git_zip": f"{base}/api/eo/{oid}/export/zip"},
        }
