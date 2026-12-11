"""Open published ontologies in Neo4j Aura (live Bolt load into the instance).

  GET  /api/platforms/neo4j/status          connection + last push
  POST /api/platforms/neo4j/open            push via server env Bolt, open Aura
  GET  /api/platforms/neo4j/cypher/{token}  backup .cypher download

Server env (not the end-user UI): STRATA_NEO4J_URI, STRATA_NEO4J_PASSWORD,
optional STRATA_NEO4J_USER / STRATA_NEO4J_DATABASE / STRATA_NEO4J_BROWSER_URL.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from knowledge_graph import neo4j_push as neo


class Neo4jOpenBody(BaseModel):
    ontology_id: str = Field(..., min_length=1, max_length=200)
    version: int | None = Field(None, ge=1, le=1_000_000)
    cap: int | None = Field(None, ge=100, le=500_000)
    # One-time Aura instance link (from Instance → Connect). Saved for later Opens.
    uri: str | None = Field(None, max_length=500)
    username: str | None = Field(None, max_length=200)
    password: str | None = Field(None, max_length=500)
    database: str | None = Field(None, max_length=200)


def register(app, platform, error) -> None:
    from api import auth as api_auth

    def who(request: Request) -> str:
        return api_auth.user_from(request)

    def graph(request: Request):
        return platform(request).layer.graph

    def guard(fn):
        try:
            return fn()
        except neo.Neo4jPushError as exc:
            raise error(400, "Neo4jError", str(exc)) from exc
        except KeyError as exc:
            raise error(404, "NotFound", str(exc).strip("'\"")) from exc
        except PermissionError as exc:
            raise error(403, "Forbidden", str(exc)) from exc
        except ValueError as exc:
            raise error(400, "BadRequest", str(exc)) from exc

    def access_published(request: Request, oid: str) -> None:
        from ontology import registry as reg
        g = graph(request)
        meta = reg.get(g, oid)
        if meta.get("live_version"):
            return
        email = who(request)
        if email:
            reg.require_access(g, oid, email)

    @app.get("/api/platforms/neo4j/status")
    def neo4j_status(request: Request):
        return guard(lambda: neo.status(graph(request), who(request)))

    @app.post("/api/platforms/neo4j/open")
    def neo4j_open(request: Request, body: Neo4jOpenBody):
        def run():
            access_published(request, body.ontology_id)
            return neo.open_in_neo4j(
                platform(request).layer,
                who(request),
                body.ontology_id,
                version=body.version,
                cap=body.cap or neo.DEFAULT_CAP,
                uri=body.uri,
                username=body.username,
                password=body.password,
                database=body.database,
            )
        return guard(run)

    @app.get("/api/platforms/neo4j/cypher/{token}")
    def neo4j_cypher(token: str):
        path = neo.take_cypher_file(token)
        if path is None or not path.exists():
            raise error(404, "NotFound", "That Neo4j transfer file expired. Click Open in Neo4j again.")
        return FileResponse(
            path,
            media_type="text/plain; charset=utf-8",
            filename=path.name if path.name.endswith(".cypher") else f"{token}.cypher",
            background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
        )

    @app.get("/api/platforms/neo4j/bloom/{token}")
    def neo4j_bloom_perspective(token: str):
        """Download a Bloom perspective for the ontology just pushed (import in Aura/Desktop Bloom)."""
        path = neo.take_cypher_file(token)
        if path is None or not path.exists():
            raise error(404, "NotFound", "That Bloom perspective expired. Click Open in Neo4j again.")
        name = path.name if path.name.endswith(".bloom-perspective") else f"{token}.bloom-perspective"
        return FileResponse(
            path,
            media_type="application/json",
            filename=name,
            background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
        )
