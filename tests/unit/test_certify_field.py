import sqlite3
from pathlib import Path

from api.service import MiddleLayer
from ontology import simple, term_attrs as ta


def test_certify_column_attribute(tmp_path: Path):
    db = tmp_path / "t.db"
    con = sqlite3.connect(db)
    con.execute("create table product(product_id int, name text)")
    con.execute("insert into product values(1, 'A')")
    con.commit()
    con.close()
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(db), source="s")
    oid = simple.create_and_build(layer, "T", ["s"])["ontology"]
    view = simple.view(layer.graph, oid)
    field = view["things"][0]["fields"][0]
    ta.certify_field(layer, oid, field["key"], by="you")
    again = simple.view(layer.graph, oid)
    got = next(f for t in again["things"] for f in t["fields"] if f["key"] == field["key"])
    assert got["certified"] is True
    assert again["summary"]["certified_fields"] >= 1
