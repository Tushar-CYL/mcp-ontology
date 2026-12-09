from ontology import query_history as qh


def test_parse_joins_and_aggregates():
    text = """
    SELECT o.id, c.name
    FROM orders o
    JOIN customers c ON o.customer_id = c.id;

    SELECT SUM(amount) FROM sales;
    """
    hints = qh.parse(text)
    assert hints["statements"] >= 2
    assert any(j["left_column"] == "customer_id" or j["right_column"] == "customer_id"
               for j in hints["joins"])
    assert any(m["fn"] == "SUM" for m in hints["measures"])


def test_read_sql_file(tmp_path):
    p = tmp_path / "hist.sql"
    p.write_text("SELECT COUNT(*) FROM batch JOIN product ON batch.product_id = product.id;",
                 encoding="utf-8")
    blob = qh.read_files([str(p)])
    hints = qh.parse(blob)
    assert hints["joins"]
