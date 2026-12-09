"""The embedded (DuckDB) database behind the reporting app.

Office laptops cannot run Postgres, so the same app code runs on one DuckDB
file. These tests pin the contract the 41 call sites rely on: psycopg-style
`%s` params, dict rows, commit/rollback, RETURNING, upserts, JSON columns,
COPY, the vector search, and the schema built from the real migrations.
"""

from __future__ import annotations

import uuid

import pytest

from backend.app.db import duck


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_APP_DB", "duckdb")
    monkeypatch.setenv("STRATA_DB_PATH", str(tmp_path / "strata.duckdb"))
    duck.reset()
    yield tmp_path / "strata.duckdb"
    duck.reset()


def test_the_schema_comes_from_the_real_migrations(db):
    with duck.connect() as con:
        have = {(r["table_schema"], r["table_name"]) for r in con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables").fetchall()}
    for t in [("app", "app_user"), ("app", "conversation"), ("app", "conversation_turn"),
              ("app", "report_instance"), ("audit", "query_log"),
              ("ontology", "ontology_class"), ("ontology", "ontology_property"),
              ("semantic", "metric_definition"), ("semantic", "glossary_term"),
              ("analytics", "brand"), ("semantic", "v_brand"), ("app", "data_source")]:
        assert t in have, f"{t} missing"
    # run again: creating the schema twice changes nothing
    duck.reset()
    with duck.connect() as con:
        assert con.execute("SELECT count(*) AS n FROM app.app_user").fetchone()["n"] == 0


def test_psycopg_style_params_and_dict_rows(db):
    with duck.connect() as con:
        con.execute("INSERT INTO app.app_user (id, email, role) VALUES (%s, %s, %s)",
                    ["u1", "u1@x.com", "manager"])
        con.commit()
    with duck.connect() as con:
        row = con.execute("SELECT id, email, role, tenant_id FROM app.app_user WHERE id = %s",
                          ["u1"]).fetchone()
    assert row == {"id": "u1", "email": "u1@x.com", "role": "manager", "tenant_id": "default"}


def test_a_literal_percent_with_params(db):
    with duck.connect() as con:
        con.execute("INSERT INTO app.app_user (id, email, role) VALUES ('a', 'a@x.com', 'viewer')")
        n = con.execute("SELECT count(*) AS n FROM app.app_user WHERE email LIKE '%%x.com' AND id = %s",
                        ["a"]).fetchone()["n"]
    assert n == 1


def test_leaving_the_block_commits_and_an_error_rolls_back(db):
    with duck.connect() as con:
        con.execute("INSERT INTO app.app_user (id, email, role) VALUES ('keep', 'k@x.com', 'viewer')")
    with pytest.raises(RuntimeError):
        with duck.connect() as con:
            con.execute("INSERT INTO app.app_user (id, email, role) VALUES ('lost', 'l@x.com', 'viewer')")
            raise RuntimeError("boom")
    with duck.connect() as con:
        ids = {r["id"] for r in con.execute("SELECT id FROM app.app_user").fetchall()}
    assert ids == {"keep"}


def test_returning_uuid_serial_and_the_default_tenant(db):
    with duck.connect() as con:
        con.execute("INSERT INTO app.app_user (id, email, role) VALUES ('u', 'u@x.com', 'manager')")
        cid = con.execute("INSERT INTO app.conversation (user_id, ontology_id) VALUES (%s, %s) RETURNING id",
                          ["u", "cpg"]).fetchone()["id"]
        assert isinstance(cid, (uuid.UUID, str))
        con.execute("INSERT INTO app.conversation_turn (conversation_id, role, content) "
                    "VALUES (%s, 'user', %s), (%s, 'assistant', %s)", [cid, "hi", cid, "hello"])
        turns = con.execute("SELECT id, role FROM app.conversation_turn ORDER BY id").fetchall()
    assert [t["role"] for t in turns] == ["user", "assistant"]
    assert turns[0]["id"] < turns[1]["id"]                    # the serial grows


def test_upsert_and_do_nothing(db):
    sql = ("INSERT INTO app.app_user (id, email, role) VALUES (%s, %s, %s) "
           "ON CONFLICT (id) DO NOTHING")
    with duck.connect() as con:
        con.execute(sql, ["x", "one@x.com", "viewer"])
        con.execute(sql, ["x", "two@x.com", "viewer"])
        assert con.execute("SELECT email FROM app.app_user WHERE id = 'x'").fetchone()["email"] == "one@x.com"
        con.execute("INSERT INTO semantic.metric_definition (metric_id, ontology_id, name, title, status) "
                    "VALUES ('m', 'o', 'n', 'T', 'draft') ON CONFLICT (metric_id) DO UPDATE SET "
                    "title = EXCLUDED.title", [])
        con.execute("INSERT INTO semantic.metric_definition (metric_id, ontology_id, name, title, status) "
                    "VALUES ('m', 'o', 'n', 'T2', 'draft') ON CONFLICT (metric_id) DO UPDATE SET "
                    "title = EXCLUDED.title", [])
        assert con.execute("SELECT title FROM semantic.metric_definition").fetchone()["title"] == "T2"


def test_json_columns_come_back_parsed_like_postgres(db):
    import json
    with duck.connect() as con:
        con.execute("INSERT INTO app.data_source (source_id, schema_name, origin, tables) "
                    "VALUES (%s, %s, %s, %s::jsonb)", ["s", "src_s", "x", json.dumps({"a": 3})])
        row = con.execute("SELECT tables FROM app.data_source WHERE source_id = 's'").fetchone()
    assert row["tables"] == {"a": 3}


def test_copy_from_stdin_text_rows_and_csv_bytes(db):
    with duck.connect() as con:
        con.execute('CREATE SCHEMA "src_t"')
        con.execute('CREATE TABLE "src_t"."a" ("x" TEXT, "y" TEXT)')
        with con.cursor() as cur, cur.copy('COPY "src_t"."a" FROM STDIN') as cp:
            cp.write_row(["1", "hello"])
            cp.write_row(["2", None])
        assert con.execute('SELECT count(*) AS n FROM "src_t"."a"').fetchone()["n"] == 2
        assert con.execute('SELECT y FROM "src_t"."a" WHERE x = %s', ["2"]).fetchone()["y"] is None
        con.execute('CREATE TABLE "src_t"."b" ("p" TEXT, "q" TEXT)')
        with con.cursor() as cur, cur.copy(
                'COPY "src_t"."b" FROM STDIN WITH (FORMAT csv, HEADER true)') as cp:
            cp.write(b"p,q\n1,a b\n2,\"c, d\"\n")
        rows = con.execute('SELECT p, q FROM "src_t"."b" ORDER BY p').fetchall()
    assert [(r["p"], r["q"]) for r in rows] == [("1", "a b"), ("2", "c, d")]


def test_cosine_search_over_glossary_embeddings(db):
    from backend.app.rag import embed as emb

    def lit(v):
        return emb.to_pgvector(v)
    a, b = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
    with duck.connect() as con:
        for tid, v in (("t1", a), ("t2", b)):
            con.execute("INSERT INTO semantic.glossary_term (term_id, term, definition, embedding) "
                        "VALUES (%s, %s, %s, %s::vector)", [tid, tid, "d", lit(v)])
        rows = con.execute(
            "SELECT term, 1 - (embedding <=> %s::vector) AS score FROM semantic.glossary_term "
            "WHERE embedding IS NOT NULL ORDER BY embedding <=> %s::vector LIMIT %s",
            [lit([0.9, 0.1, 0.0]), lit([0.9, 0.1, 0.0]), 2]).fetchall()
    assert [r["term"] for r in rows] == ["t1", "t2"]
    assert rows[0]["score"] > rows[1]["score"] and 0.9 < rows[0]["score"] <= 1.0


def test_postgres_only_statements_are_harmless(db):
    with duck.connect() as con:
        con.execute("SELECT set_config('app.current_tenant_id', %s, true)", ["default"])
        con.execute("SET LOCAL statement_timeout = '15s'")
        con.execute("LOAD 'age'")
        con.execute('SET search_path = ag_catalog, "$user", public')
        con.execute('GRANT SELECT ON ALL TABLES IN SCHEMA "app" TO reporting_ro')
        assert con.execute("SELECT 1 AS one").fetchone()["one"] == 1


def test_concurrent_connections_do_not_break_each_other(db):
    import concurrent.futures as cf

    def work(i):
        with duck.connect() as con:
            con.execute("INSERT INTO app.app_user (id, email, role) VALUES (%s, %s, 'viewer')",
                        [f"u{i}", f"u{i}@x.com"])
        with duck.connect() as con:
            return con.execute("SELECT count(*) AS n FROM app.app_user").fetchone()["n"]
    with cf.ThreadPoolExecutor(8) as pool:
        list(pool.map(work, range(24)))
    with duck.connect() as con:
        assert con.execute("SELECT count(*) AS n FROM app.app_user").fetchone()["n"] == 24


def test_the_read_only_runner_refuses_writes_and_other_tables(db):
    from backend.app.sql.executor import run_sql
    with duck.connect() as con:
        con.execute("INSERT INTO analytics.brand (brand_id, brand_name, business_unit) "
                    "VALUES ('b1', 'Glow', 'Skin'), ('b2', 'Pure', 'Hair')")
    ok = run_sql("SELECT brand_name FROM semantic.v_brand ORDER BY brand_name")
    assert ok["ok"] and [r["brand_name"] for r in ok["rows"]] == ["Glow", "Pure"]
    assert ok["columns"] == ["brand_name"] and ok["row_count"] == 2
    for bad in ("DELETE FROM analytics.brand", "SELECT brand_name FROM analytics.brand",
                "SELECT email FROM app.app_user", "DROP TABLE analytics.brand"):
        r = run_sql(bad)
        assert not r["ok"], bad
    with duck.connect() as con:                 # nothing was touched
        assert con.execute("SELECT count(*) AS n FROM analytics.brand").fetchone()["n"] == 2


@pytest.mark.parametrize("filename", ["app.duckdb", "semantic.duckdb", "graph.duckdb"])
def test_the_file_may_be_named_like_a_schema(tmp_path, monkeypatch, filename):
    """DuckDB names a catalog after its file; `app.duckdb` used to make every
    `app.` table ambiguous."""
    monkeypatch.setenv("STRATA_APP_DB", "duckdb")
    monkeypatch.setenv("STRATA_DB_PATH", str(tmp_path / filename))
    duck.reset()
    try:
        with duck.connect() as con:
            con.execute("INSERT INTO app.app_user (id, email, role) VALUES ('u', 'u@x.com', 'viewer')")
        with duck.connect() as con:
            assert con.execute("SELECT count(*) AS n FROM app.app_user").fetchone()["n"] == 1
            assert con.execute("SELECT count(*) AS n FROM semantic.metric_definition").fetchone()["n"] == 0
    finally:
        duck.reset()
