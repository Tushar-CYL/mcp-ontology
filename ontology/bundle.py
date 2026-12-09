"""A published ontology as one downloadable package.

    manifest.json     the unique id (ontology@vN), who certified and published it,
                      and what the sources looked like at that moment
    definitions.json  every definition frozen in that version (things, fields,
                      links, meanings, rules, metrics, data contracts)
    ontology/         the same as ontology-as-code: OWL/Turtle, SHACL shapes, JSON
                      per concept and per data contract, README, CHANGELOG
    graph/            (optional) the knowledge graph as it is now: Neo4j import
                      files, RDF triples and a JSON graph

The package is the unit that is published, archived, reviewed and moved between
machines. It is built from the frozen version, so it never changes after the
fact: the same ``ontology@vN`` always gives the same definitions.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ontology import lifecycle as lc
from ontology import publish as pub
from ontology import registry as reg


def manifest(graph, ontology_id: str, version: int | None = None,
             includes: list[str] | None = None) -> dict:
    v = reg.version(graph, ontology_id, version)
    meta = v.get("meta") or {}
    onto = reg.get(graph, ontology_id)
    return {
        "package": "strata.ontology-bundle/v1",
        "ref": lc.ref(ontology_id, v["version"]),
        "ontology_id": ontology_id,
        "name": onto["name"],
        "domain": onto["domain"],
        "version": v["version"],
        "state": v["state"],
        "published_at": v["published_at"],
        "published_by": v["by"],
        "notes": v["notes"],
        "certified_by": meta.get("certified_by"),
        "certified_at": meta.get("certified_at"),
        "certification": meta.get("cert_mode"),
        "certification_note": meta.get("certify_note"),
        "previous_version": meta.get("previous_version"),
        "changes": meta.get("changes"),
        "sources_at_publish": meta.get("sources", []),
        "items": len(v["items"]),
        "includes": includes or ["definitions", "ontology"],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def build_bundle(layer, ontology_id: str, version: int | None = None,
                 include_graph: bool = False, graph_limit: int = 100_000) -> Path:
    """Write the package to a temporary zip and return its path."""
    graph = layer.graph
    v = reg.version(graph, ontology_id, version)        # raises when not published
    work = Path(tempfile.mkdtemp(prefix="strata_bundle_"))
    includes = ["definitions", "ontology"]
    try:
        (work / "definitions.json").write_text(
            json.dumps({"ref": lc.ref(ontology_id, v["version"]), "items": v["items"]},
                       indent=2, default=str), encoding="utf-8")
        pub.export_folder(graph, ontology_id, work / "ontology", version=v["version"])
        if include_graph:
            from knowledge_graph import explore as kg
            gdir = work / "graph"
            gdir.mkdir()
            kg.export_neo4j(layer, ontology_id, gdir / "neo4j")
            kg.export_rdf(layer, ontology_id, gdir / f"{ontology_id}.nt")
            (gdir / "graph.json").write_text(
                json.dumps(kg.export_json_graph(layer, ontology_id, limit=graph_limit),
                           default=str), encoding="utf-8")
            includes.append("graph")
        (work / "manifest.json").write_text(
            json.dumps(manifest(graph, ontology_id, v["version"], includes),
                       indent=2, default=str), encoding="utf-8")
        out = Path(tempfile.mkdtemp(prefix="strata_zip_")) / \
            f"{ontology_id}-v{v['version']}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(work.rglob("*")):
                if path.is_file():
                    zf.write(path, path.relative_to(work).as_posix())
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)
