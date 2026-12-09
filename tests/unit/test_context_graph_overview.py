"""Context graph overview — visual node/link shape."""

from __future__ import annotations

from context.graph_overview import overview


class _FakeSql:
    def __call__(self, q):
        if "date_trunc" in q or "strftime" in q:
            return [("2024-01", 3), ("2024-02", 5)]
        if "count(*)" in q.lower():
            return [(10,)]
        return []


class _FakeGraph:
    def sql(self, q):
        return _FakeSql()(q)


class _FakeLayer:
    def __init__(self, graph):
        self.graph = graph


def test_overview_returns_visual_graph(monkeypatch):
    view = {
        "id": "cpg", "name": "CPG",
        "things": [
            {"key": "brand", "name": "Brand", "records": 80, "description": "A brand"},
            {"key": "order", "name": "Order", "records": 40, "description": ""},
        ],
        "links": [{
            "key": "r1", "from_thing": "Order", "to_thing": "Brand",
            "verb": "for", "label": "Order → Brand", "data_proved": True,
        }],
        "process_links": [{
            "thing": "Brand", "thing_key": "brand", "predicate": "uses",
            "activity_id": "a1", "activity_name": "Launch", "stage": "Go-to-market",
        }],
        "calculations": [{
            "key": "sql_attr:x", "name": "revenue", "thing": "Brand", "thing_key": "brand",
            "status": "certified", "expression": "sum(x)", "validated": True,
        }],
        "notes": [],
    }
    monkeypatch.setattr("context.graph_overview.simple.view", lambda g, oid: view)
    monkeypatch.setattr("context.graph_overview.kg.model", lambda layer, oid: {
        "sets": {}, "graphs": {}, "links": [],
    })
    out = overview(_FakeLayer(_FakeGraph()), "cpg")
    assert out["ontology"]["id"] == "cpg"
    assert out["summary"]["entities"] >= 1
    assert out["nodes"]
    assert out["links"]
    kinds = {n["kind"] for n in out["nodes"]}
    assert "entity" in kinds
    assert "event" in kinds or "action" in kinds
    entities = [n for n in out["nodes"] if n["kind"] == "entity"]
    assert entities
    assert entities[0]["seed_facts"]
    assert "records" in entities[0]["seed_facts"][0]["text"].lower()
    actions = [n for n in out["nodes"] if n["kind"] == "action" and n.get("seed_facts")]
    assert actions
