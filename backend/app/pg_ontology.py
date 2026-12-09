"""Postgres-backed ontology view, in the shape the layer tools expect.

Once the ontology is loaded into Postgres (``ontology.ontology_class`` /
``ontology_property`` / ``ontology_synonym`` + the AGE graph ``strata_kg``), the
backend's ontology and knowledge-graph tools read from here instead of the
DuckDB ``ontology.simple.view``. The returned shape mirrors that view so the
tools need no change beyond their data source:

    {"things": [{key, name, description, records, fields, tables, synonyms}],
     "links":  [{from_thing, to_thing, label, verb}]}
"""

from __future__ import annotations

from backend.app import kgstore
from backend.app.db.engine import connect


def has_data(ontology_id: str = "cpg") -> bool:
    try:
        with connect() as con:
            row = con.execute(
                "SELECT count(*) AS n FROM ontology.ontology_class WHERE ontology_id = %s",
                [ontology_id],
            ).fetchone()
        return int(row["n"]) > 0
    except Exception:  # noqa: BLE001
        return False


def _edges(con, ontology_id: str) -> list[dict]:
    return [{"from_thing": a, "to_thing": b, "label": p, "verb": p, "from": None, "to": None}
            for a, b, p in kgstore.edges(con, ontology_id)]


def view(ontology_id: str = "cpg") -> dict:
    with connect() as con:
        classes = con.execute(
            "SELECT id, label, description, source_table, record_count "
            "FROM ontology.ontology_class WHERE ontology_id = %s ORDER BY label",
            [ontology_id],
        ).fetchall()
        props = con.execute(
            "SELECT p.class_id, p.label, p.column_name, p.meaning "
            "FROM ontology.ontology_property p JOIN ontology.ontology_class c ON c.id = p.class_id "
            "WHERE c.ontology_id = %s", [ontology_id],
        ).fetchall()
        syns = con.execute(
            "SELECT s.class_id, s.synonym "
            "FROM ontology.ontology_synonym s JOIN ontology.ontology_class c ON c.id = s.class_id "
            "WHERE c.ontology_id = %s", [ontology_id],
        ).fetchall()
        links = _edges(con, ontology_id)

    props_by: dict[str, list] = {}
    for p in props:
        props_by.setdefault(p["class_id"], []).append(p)
    syns_by: dict[str, list] = {}
    for s in syns:
        syns_by.setdefault(s["class_id"], []).append(s["synonym"])

    things = []
    for c in classes:
        fields = [{"name": p["label"], "column": p["column_name"], "table": c["source_table"],
                   "meaning": p["meaning"] or "", "role": "", "type": None,
                   "by": "metadata", "check": "unchecked"}
                  for p in props_by.get(c["id"], [])]
        things.append({
            "key": c["id"], "name": c["label"], "description": c["description"] or "",
            "records": int(c["record_count"] or 0), "fields": fields,
            "tables": [c["source_table"]], "synonyms": syns_by.get(c["id"], []),
        })
    return {"things": things, "links": links, "rejected_links": [], "hierarchies": [],
            "notes": [], "calculations": [], "findings": []}
