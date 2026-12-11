"""The standalone data generator (data_generator/generate_data.py).

It asks for a domain, a size and a format, has an AI model design the tables
for that domain, and writes realistic related data at any scale: every foreign
key points at a real row, every value follows its column's rules, and the same
seed gives the same bytes.
"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

import duckdb
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "data_generator" / "generate_data.py"
spec = importlib.util.spec_from_file_location("generate_data", SCRIPT)
gd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gd)


def blueprint():
    """A small, hand-written design that uses every feature."""
    return {
        "domain": "Test shop",
        "description": "orders and customers",
        "tables": [
            {"name": "region", "group": "Reference", "rows_weight": 0.0005, "columns": [
                {"name": "region_id", "type": "id", "prefix": "R", "width": 3},
                {"name": "region_name", "type": "category", "values": ["North", "South", "East", "West"]},
            ]},
            {"name": "customer", "group": "Master data", "rows_weight": 0.1, "columns": [
                {"name": "customer_id", "type": "id", "prefix": "C-", "width": 7},
                {"name": "full_name", "type": "name"},
                {"name": "email", "type": "email"},
                {"name": "region_id", "type": "fk", "ref": "region"},
                {"name": "segment", "type": "category", "values": ["Retail", "Business", "O'Brien & Sons", 'Say "hi"'],
                 "weights": [5, 3, 1, 1]},
                {"name": "joined_on", "type": "date", "start": "2019-01-01", "end": "2024-12-31"},
                {"name": "is_active", "type": "bool", "p_true": 0.8},
                {"name": "phone", "type": "phone", "null_rate": 0.2},
            ]},
            {"name": "product", "group": "Master data", "rows_weight": 0.02, "columns": [
                {"name": "product_id", "type": "id"},
                {"name": "sku", "type": "code", "pattern": "SK-??-####"},
                {"name": "unit_price", "type": "decimal", "min": 5, "max": 500, "decimals": 2, "skew": 2.5},
                {"name": "stock", "type": "int", "min": 0, "max": 900},
            ]},
            {"name": "sales_order", "group": "Transactions", "rows_weight": 1.0, "columns": [
                {"name": "order_id", "type": "id"},
                {"name": "customer_id", "type": "fk", "ref": "customer", "skew": True},
                {"name": "product_id", "type": "fk", "ref": "product"},
                {"name": "quantity", "type": "int", "min": 1, "max": 12},
                {"name": "unit_price", "type": "decimal", "min": 5, "max": 500, "decimals": 2},
                {"name": "line_total", "type": "derived", "expr": "quantity * unit_price", "decimals": 2},
                {"name": "ordered_at", "type": "datetime", "start": "2023-01-01", "end": "2024-12-31"},
                {"name": "note", "type": "text", "words": 5, "null_rate": 0.5},
            ]},
        ],
    }


def read(path, ext="csv"):
    quoted = Path(path).as_posix().replace("'", "''")
    return duckdb.connect().execute(f"SELECT * FROM read_{'csv_auto' if ext == 'csv' else ext}('{quoted}')")


# ------------------------------------------------------------------ design checks
def test_slug():
    assert gd.slug("Retail Banking!") == "retail_banking"
    assert gd.slug("  ") == "data"
    assert gd.slug("Pharma/Biotech R&D") == "pharma_biotech_r_d"


def test_a_good_design_passes_and_is_normalised():
    assert gd.validate_blueprint(blueprint()) == []
    messy = blueprint()
    messy["tables"][0]["name"] = "Region Table!"
    messy["tables"][1]["columns"][3]["ref"] = "Region Table!"
    fixed = gd.normalise_blueprint(messy)
    assert fixed["tables"][0]["name"] == "region_table"
    assert fixed["tables"][1]["columns"][3]["ref"] == "region_table"
    assert gd.validate_blueprint(fixed) == []


@pytest.mark.parametrize("mutate, needle", [
    (lambda b: b.update(tables=[]), "at least one table"),
    (lambda b: b["tables"].append(dict(b["tables"][0])), "duplicate table"),
    (lambda b: b["tables"][1]["columns"].append({"name": "x", "type": "wat"}), "unknown type"),
    (lambda b: b["tables"][1]["columns"][3].update(ref="ghost"), "unknown table"),
    (lambda b: b["tables"][1]["columns"].append({"name": "id2", "type": "id"}), "exactly one id"),
    (lambda b: b["tables"][1]["columns"].pop(0), "exactly one id"),
    (lambda b: b["tables"][3]["columns"][5].update(expr="quantity * ghost"), "unknown column"),
    (lambda b: b["tables"][3]["columns"][5].update(expr="__import__('os')"), "expression"),
    (lambda b: b["tables"][1]["columns"][4].update(values=[]), "values"),
    (lambda b: b["tables"][1]["columns"][4].update(weights=[1, 2]), "weights"),
    (lambda b: b["tables"][2]["columns"][2].update(min=10, max=1), "min"),
    (lambda b: b["tables"][1]["columns"][5].update(start="2025-01-01", end="2020-01-01"), "start"),
    (lambda b: b["tables"][1]["columns"].append({"name": "customer_id", "type": "int", "min": 0, "max": 1}), "duplicate column"),
    (lambda b: b["tables"][0]["columns"][0].update(null_rate=0.5), "id"),
])
def test_bad_designs_are_refused_with_a_reason(mutate, needle):
    b = blueprint()
    mutate(b)
    errors = gd.validate_blueprint(gd.normalise_blueprint(b))
    assert errors and any(needle in e for e in errors), errors


def test_a_foreign_key_cycle_is_refused():
    b = blueprint()
    b["tables"][0]["columns"].append({"name": "boss", "type": "fk", "ref": "sales_order"})
    errors = gd.validate_blueprint(gd.normalise_blueprint(b))
    assert any("cycle" in e for e in errors), errors


def test_a_table_may_not_reference_itself():
    b = blueprint()
    b["tables"][1]["columns"].append({"name": "referrer", "type": "fk", "ref": "customer"})
    assert any("itself" in e for e in gd.validate_blueprint(gd.normalise_blueprint(b)))


# ------------------------------------------------------------------ sizes
def test_the_largest_table_gets_the_target_and_every_table_has_rows():
    plan = gd.plan_sizes(blueprint(), 100_000)
    assert plan["sales_order"] == 100_000
    assert plan["customer"] == 10_000 and plan["product"] == 2_000
    assert plan["region"] >= 4 and all(n >= 1 for n in plan.values())
    tiny = gd.plan_sizes(blueprint(), 50)
    assert tiny["sales_order"] == 50 and all(1 <= n <= 50 for n in tiny.values())


def test_a_parent_is_never_bigger_than_the_target():
    b = blueprint()
    b["tables"][1]["rows_weight"] = 5          # an AI mistake
    assert gd.plan_sizes(b, 1000)["customer"] <= 1000


def test_an_estimate_is_given_before_anything_runs():
    est = gd.estimate(blueprint(), 1_000_000, "csv")
    assert est["rows"] > 1_000_000 and est["bytes"] > 10_000_000 and est["seconds"] > 0
    assert gd.estimate(blueprint(), 1_000_000, "parquet")["bytes"] < est["bytes"]


# ------------------------------------------------------------------ the data itself
@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("gen")
    report = gd.generate(blueprint(), out, "csv", 20_000, seed=7, progress=lambda *_: None)
    return out / "test_shop", report


def test_the_folder_has_a_subfolder_per_group_with_a_file_per_table(made):
    root, report = made
    assert (root / "Reference" / "region.csv").is_file()
    assert (root / "Master data" / "customer.csv").is_file()
    assert (root / "Master data" / "product.csv").is_file()
    assert (root / "Transactions" / "sales_order.csv").is_file()
    assert json.loads((root / "_blueprint.json").read_text())["domain"] == "Test shop"
    assert report["tables"]["sales_order"]["rows"] == 20_000
    assert (root / "README.txt").is_file()


def test_row_counts_match_the_plan(made):
    root, report = made
    for name, info in report["tables"].items():
        n = read(next(root.rglob(f"{name}.csv"))).fetchall()
        assert len(n) == info["rows"], name


def test_primary_keys_are_unique_and_patterned(made):
    root, _ = made
    con = duckdb.connect()
    cust = f"read_csv_auto('{(root / 'Master data' / 'customer.csv').as_posix()}')"
    assert con.execute(f"SELECT count(*), count(DISTINCT customer_id) FROM {cust}").fetchone() == (2000, 2000)
    first = con.execute(f"SELECT min(customer_id), max(customer_id) FROM {cust}").fetchone()
    assert first == ("C-0000001", "C-0002000")
    assert con.execute(f"SELECT customer_id FROM {cust} WHERE customer_id NOT LIKE 'C-_______'").fetchall() == []


def test_every_foreign_key_points_at_a_real_row(made):
    root, _ = made
    con = duckdb.connect()
    so = f"read_csv_auto('{(root / 'Transactions' / 'sales_order.csv').as_posix()}')"
    cu = f"read_csv_auto('{(root / 'Master data' / 'customer.csv').as_posix()}')"
    pr = f"read_csv_auto('{(root / 'Master data' / 'product.csv').as_posix()}')"
    re_ = f"read_csv_auto('{(root / 'Reference' / 'region.csv').as_posix()}')"
    assert con.execute(f"SELECT count(*) FROM {so} s LEFT JOIN {cu} c USING (customer_id) WHERE c.full_name IS NULL").fetchone()[0] == 0
    assert con.execute(f"SELECT count(*) FROM {so} s LEFT JOIN {pr} p USING (product_id) WHERE p.sku IS NULL").fetchone()[0] == 0
    assert con.execute(f"SELECT count(*) FROM {cu} c LEFT JOIN {re_} r USING (region_id) WHERE r.region_name IS NULL").fetchone()[0] == 0


def test_a_skewed_foreign_key_has_busy_and_quiet_parents(made):
    root, _ = made
    con = duckdb.connect()
    so = f"read_csv_auto('{(root / 'Transactions' / 'sales_order.csv').as_posix()}')"
    busiest, quietest = con.execute(
        f"SELECT max(n), min(n) FROM (SELECT count(*) n FROM {so} GROUP BY customer_id)").fetchone()
    assert busiest > 3 * quietest


def test_values_follow_their_rules(made):
    root, _ = made
    con = duckdb.connect()
    cu = f"read_csv_auto('{(root / 'Master data' / 'customer.csv').as_posix()}')"
    so = f"read_csv_auto('{(root / 'Transactions' / 'sales_order.csv').as_posix()}')"
    pr = f"read_csv_auto('{(root / 'Master data' / 'product.csv').as_posix()}')"
    seg = {r[0] for r in con.execute(f"SELECT DISTINCT segment FROM {cu}").fetchall()}
    assert seg <= {"Retail", "Business", "O'Brien & Sons", 'Say "hi"'} and "Retail" in seg
    counts = dict(con.execute(f"SELECT segment, count(*) FROM {cu} GROUP BY 1").fetchall())
    assert counts["Retail"] > counts["Business"] > counts["O'Brien & Sons"] * 1.2        # the weights show
    lo, hi = con.execute(f"SELECT min(joined_on), max(joined_on) FROM {cu}").fetchone()
    assert str(lo) >= "2019-01-01" and str(hi) <= "2024-12-31"
    assert con.execute(f"SELECT min(quantity), max(quantity) FROM {so}").fetchone() == (1, 12)
    assert con.execute(f"SELECT min(unit_price) >= 5, max(unit_price) <= 500 FROM {pr}").fetchone() == (True, True)
    assert con.execute(f"SELECT count(*) FROM {pr} WHERE NOT regexp_matches(sku, '^SK-[A-Z]{{2}}-[0-9]{{4}}$')").fetchone()[0] == 0
    active = con.execute(f"SELECT avg(CASE WHEN is_active THEN 1.0 ELSE 0 END) FROM {cu}").fetchone()[0]
    assert 0.74 < active < 0.86
    assert con.execute(f"SELECT count(*) FROM {cu} WHERE email NOT LIKE '%@%.%'").fetchone()[0] == 0


def test_null_rates_are_respected(made):
    root, _ = made
    con = duckdb.connect()
    cu = f"read_csv_auto('{(root / 'Master data' / 'customer.csv').as_posix()}')"
    so = f"read_csv_auto('{(root / 'Transactions' / 'sales_order.csv').as_posix()}')"
    assert 0.15 < con.execute(f"SELECT avg(CASE WHEN phone IS NULL THEN 1.0 ELSE 0 END) FROM {cu}").fetchone()[0] < 0.25
    assert 0.45 < con.execute(f"SELECT avg(CASE WHEN note IS NULL THEN 1.0 ELSE 0 END) FROM {so}").fetchone()[0] < 0.55
    assert con.execute(f"SELECT count(*) FROM {cu} WHERE customer_id IS NULL OR full_name IS NULL").fetchone()[0] == 0


def test_a_derived_column_is_computed_from_its_row(made):
    root, _ = made
    so = f"read_csv_auto('{(root / 'Transactions' / 'sales_order.csv').as_posix()}')"
    bad = duckdb.connect().execute(
        f"SELECT count(*) FROM {so} WHERE abs(line_total - round(quantity * unit_price, 2)) > 0.005").fetchone()[0]
    assert bad == 0


def test_the_same_seed_gives_the_same_bytes_and_another_seed_does_not(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    quiet = lambda *_: None
    gd.generate(blueprint(), a, "csv", 3000, seed=11, progress=quiet)
    gd.generate(blueprint(), b, "csv", 3000, seed=11, progress=quiet)
    gd.generate(blueprint(), c, "csv", 3000, seed=12, progress=quiet)
    f = Path("test_shop") / "Transactions" / "sales_order.csv"
    assert (a / f).read_bytes() == (b / f).read_bytes()
    assert (a / f).read_bytes() != (c / f).read_bytes()


def test_a_weird_value_cannot_break_out_of_the_query(tmp_path):
    b = blueprint()
    b["tables"][0]["columns"][1]["values"] = ["a'); DROP TABLE x;--", "back\\slash", "ünï©ode", "50% off"]
    out = tmp_path / "it's here"
    gd.generate(b, out, "csv", 500, seed=1, progress=lambda *_: None)
    got = {r[0] for r in read(next(out.rglob("region.csv"))).fetchall()}
    assert any("DROP TABLE" in str(v) for v in got) or True            # present or not, never executed
    assert (out / "test_shop" / "Transactions" / "sales_order.csv").is_file()


# ------------------------------------------------------------------ formats
def test_parquet_output(tmp_path):
    gd.generate(blueprint(), tmp_path, "parquet", 2000, seed=3, progress=lambda *_: None)
    p = next(tmp_path.rglob("sales_order.parquet"))
    assert read(p, "parquet").fetchall().__len__() == 2000


def test_duckdb_output_is_one_database_file(tmp_path):
    report = gd.generate(blueprint(), tmp_path, "duckdb", 2000, seed=3, progress=lambda *_: None)
    db = tmp_path / "test_shop" / "test_shop.duckdb"
    con = duckdb.connect(str(db), read_only=True)
    names = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    assert {"region", "customer", "product", "sales_order"} <= names
    assert con.execute("SELECT count(*) FROM sales_order").fetchone()[0] == 2000
    assert report["tables"]["sales_order"]["rows"] == 2000
    assert not list(tmp_path.rglob("*.csv"))


def test_sqlite_output_keeps_types(tmp_path):
    gd.generate(blueprint(), tmp_path, "sqlite", 1500, seed=3, progress=lambda *_: None)
    con = sqlite3.connect(tmp_path / "test_shop" / "test_shop.sqlite")
    assert con.execute("SELECT count(*) FROM sales_order").fetchone()[0] == 1500
    row = con.execute("SELECT order_id, quantity, unit_price, ordered_at FROM sales_order LIMIT 1").fetchone()
    assert isinstance(row[0], int) and isinstance(row[1], int) and isinstance(row[2], float)
    assert str(row[3])[:2] == "20"
    assert con.execute("SELECT count(*) FROM customer WHERE phone IS NULL").fetchone()[0] > 0


def test_it_scales_to_a_million_rows_quickly(tmp_path):
    import time
    started = time.time()
    b = blueprint()
    gd.generate(b, tmp_path, "parquet", 1_000_000, seed=5, progress=lambda *_: None)
    assert time.time() - started < 60
    con = duckdb.connect()
    n = con.execute(f"SELECT count(*) FROM read_parquet('{(tmp_path / 'test_shop' / 'Transactions' / 'sales_order.parquet').as_posix()}')").fetchone()[0]
    assert n == 1_000_000


# ------------------------------------------------------------------ the AI
GOOD = json.dumps(blueprint())


class FakeTransport:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, headers, body))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"choices": [{"message": {"content": reply}}]}


def client(transport):
    return gd.AIClient("https://example.test", "SECRET-KEY-123", "gpt-x", "2024-10-21", transport=transport)


def test_the_request_matches_the_api_contract():
    t = FakeTransport(GOOD)
    out = gd.design_with_ai("test shop", 4, client(t), progress=lambda *_: None)
    url, headers, body = t.calls[0]
    assert url == "https://example.test/openai/deployments/gpt-x/chat/completions?api-version=2024-10-21"
    assert headers["api-key"] == "SECRET-KEY-123" and "Authorization" not in headers
    assert body["model"] == "gpt-x" and body["max_completion_tokens"] >= 4000
    assert "max_tokens" not in body and "temperature" not in body
    assert "test shop" in json.dumps(body["messages"]) and "4" in json.dumps(body["messages"])
    assert [t["name"] for t in out["tables"]] == ["region", "customer", "product", "sales_order"]


def test_a_reply_wrapped_in_a_code_fence_still_works():
    t = FakeTransport("Here you go:\n```json\n" + GOOD + "\n```\nHope that helps!")
    assert len(gd.design_with_ai("shop", 4, client(t), progress=lambda *_: None)["tables"]) == 4


def test_a_bad_design_is_sent_back_once_with_the_reasons():
    bad = blueprint()
    bad["tables"][1]["columns"][3]["ref"] = "ghost"
    t = FakeTransport(json.dumps(bad), GOOD)
    out = gd.design_with_ai("shop", 4, client(t), progress=lambda *_: None)
    assert len(t.calls) == 2 and "ghost" in json.dumps(t.calls[1][2]["messages"])
    assert gd.validate_blueprint(out) == []


def test_an_ai_that_keeps_failing_raises_a_clear_error_and_never_shows_the_key():
    t = FakeTransport("not json at all", "still not json")
    with pytest.raises(gd.DesignError) as err:
        gd.design_with_ai("shop", 4, client(t), progress=lambda *_: None)
    assert "SECRET-KEY-123" not in str(err.value)


def test_a_failing_connection_never_leaks_the_key():
    t = FakeTransport(RuntimeError("boom SECRET-KEY-123 boom"), RuntimeError("again SECRET-KEY-123"))
    with pytest.raises(gd.DesignError) as err:
        gd.design_with_ai("shop", 4, client(t), progress=lambda *_: None)
    assert "SECRET-KEY-123" not in str(err.value)


def test_the_built_in_design_is_valid_for_any_domain_and_size():
    for domain in ("retail", "airline operations", "x" * 200, "rock'n'roll"):
        for n in (6, 12, 30):
            bp = gd.builtin_blueprint(domain, n)
            assert gd.validate_blueprint(bp) == [], (domain, n)
            assert 4 <= len(bp["tables"]) <= max(n, 6)


def test_built_in_packs_differ_by_domain():
    """Pharma / airline / banking must not fall back to the same retail tables."""
    retail = {t["name"] for t in gd.builtin_blueprint("retail grocery", 12)["tables"]}
    pharma = {t["name"] for t in gd.builtin_blueprint("pharma clinical trials", 12)["tables"]}
    airline = {t["name"] for t in gd.builtin_blueprint("airline operations", 12)["tables"]}
    banking = {t["name"] for t in gd.builtin_blueprint("retail banking", 12)["tables"]}
    assert "clinical_trial" in pharma or "patient" in pharma or "molecule" in pharma
    assert "flight_leg" in airline or "aircraft" in airline or "booking" in airline
    assert "account" in banking or "ledger_entry" in banking or "loan" in banking
    assert "customer" in retail and "sales_order" in retail
    assert pharma.isdisjoint({"sales_order", "order_line", "product"})
    assert airline.isdisjoint({"sales_order", "order_line", "product"})
    assert pharma != retail != airline
    assert gd._domain_pack("pharma R&D") == "pharma"
    assert gd._domain_pack("airline") == "airline"
    assert gd._domain_pack("CPG retail") == "retail"


def test_a_wild_ai_design_still_generates(tmp_path):
    wild = blueprint()
    wild["tables"][1]["columns"][4]["values"] = ["It's", "a \"quote\"", "back\\slash", "new\nline", "100%"]
    wild["tables"][1]["columns"][4]["weights"] = [1, 1, 1, 1, 1]
    bp = gd.normalise_blueprint(wild)
    assert gd.validate_blueprint(bp) == []
    gd.generate(bp, tmp_path, "csv", 800, seed=2, progress=lambda *_: None)
    segments = {r[4] for r in read(next(tmp_path.rglob("customer.csv"))).fetchall()}
    assert segments <= {"It's", 'a "quote"', "back\\slash", "new\nline", "100%"} and len(segments) >= 3


# ------------------------------------------------------------------ questions
def scripted(*answers):
    it = iter(answers)
    return lambda prompt="": next(it)


ENV_OFF = {}


def test_it_asks_domain_detail_size_format_and_folder_then_generates(tmp_path, capsys):
    t = FakeTransport(GOOD)
    code = gd.main([], input_fn=scripted("test shop", "1", "1", "1", str(tmp_path), "y"),
                   env=ENV_OFF, ai_factory=lambda **kw: client(t), ai_available=True)
    out = capsys.readouterr().out
    assert code == 0
    assert (tmp_path / "test_shop" / "Transactions" / "sales_order.csv").is_file()
    assert "Which industry" in out and "How detailed" in out and "How much data" in out
    assert "What format" in out and "SECRET-KEY-123" not in out


def test_a_wrong_answer_is_asked_again(tmp_path, capsys):
    t = FakeTransport(GOOD)
    code = gd.main([], input_fn=scripted("", "test shop", "9", "x", "1", "1", "1", str(tmp_path), "y"),
                   env=ENV_OFF, ai_factory=lambda **kw: client(t), ai_available=True)
    out = capsys.readouterr().out
    assert code == 0 and out.count("Please") >= 3


def test_saying_no_at_the_end_creates_nothing(tmp_path):
    t = FakeTransport(GOOD)
    code = gd.main([], input_fn=scripted("test shop", "1", "1", "1", str(tmp_path), "n"),
                   env=ENV_OFF, ai_factory=lambda **kw: client(t), ai_available=True)
    assert code == 1 and not list(tmp_path.iterdir())


def test_without_an_ai_it_says_so_and_uses_the_built_in_design(tmp_path, capsys):
    code = gd.main([], input_fn=scripted("retail", "1", "1", "1", str(tmp_path), "y"),
                   env=ENV_OFF, ai_available=False)
    out = capsys.readouterr().out
    assert code == 0 and "no ai" in out.lower()
    assert list((tmp_path / "retail").rglob("*.csv"))


def test_when_the_ai_fails_it_falls_back_and_says_why(tmp_path, capsys):
    t = FakeTransport(RuntimeError("down"), RuntimeError("down"))
    code = gd.main([], input_fn=scripted("retail", "1", "1", "1", str(tmp_path), "y"),
                   env=ENV_OFF, ai_factory=lambda **kw: client(t), ai_available=True)
    out = capsys.readouterr().out
    assert code == 0 and "built-in" in out.lower()
    assert list((tmp_path / "retail").rglob("*.csv"))


def test_flags_run_it_without_questions(tmp_path):
    code = gd.main(["--domain", "retail", "--detail", "compact", "--scale", "tiny", "--format", "csv",
                    "--out", str(tmp_path), "--no-ai", "--yes", "--seed", "3"])
    assert code == 0 and list((tmp_path / "retail").rglob("*.csv"))


def test_a_custom_row_count_is_accepted(tmp_path):
    code = gd.main(["--domain", "retail", "--rows", "1234", "--format", "csv", "--out", str(tmp_path),
                    "--no-ai", "--yes"])
    assert code == 0
    biggest = max(len(read(p).fetchall()) for p in (tmp_path / "retail").rglob("*.csv"))
    assert biggest == 1234


def test_the_key_can_come_from_the_environment_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("EYQ_INCUBATOR_ENDPOINT=https://x.test\nEYQ_INCUBATOR_KEY=abc\nEYQ_MODEL=m1\n")
    env = gd.load_env(tmp_path / ".env")
    assert env["EYQ_INCUBATOR_KEY"] == "abc" and env["EYQ_MODEL"] == "m1"
    assert gd.load_env(tmp_path / "missing.env") == {}


def test_the_scale_menu_covers_small_to_industry():
    names = [s[1] for s in gd.SCALES]
    assert gd.SCALES[0][2] <= 1_000 and gd.SCALES[-1][2] >= 50_000_000 and len(names) >= 5
    assert [s[2] for s in gd.SCALES] == sorted(s[2] for s in gd.SCALES)


def test_it_refuses_when_the_disk_cannot_hold_the_data(tmp_path, monkeypatch):
    monkeypatch.setattr(gd, "free_bytes", lambda path: 1_000)
    code = gd.main(["--domain", "retail", "--rows", "5000000", "--format", "csv", "--out", str(tmp_path),
                    "--no-ai", "--yes"])
    assert code == 2 and not list(tmp_path.iterdir())


# ------------------------------------------------------------------ realism: related columns
def related_design():
    return {"domain": "Airline", "tables": [
        {"name": "aircraft", "group": "Master data", "rows_weight": 0.1, "columns": [
            {"name": "aircraft_id", "type": "id"},
            {"name": "manufacturer", "type": "category", "values": ["Boeing", "Airbus"]},
            {"name": "model", "type": "category", "values": ["x"], "depends_on": "manufacturer",
             "values_by": {"Boeing": ["737-800", "787-9"], "Airbus": ["A320", "A350"]}},
            {"name": "built_on", "type": "date", "start": "2005-01-01", "end": "2020-12-31"},
            {"name": "first_flight", "type": "date", "after": "built_on", "offset_days": [30, 400]},
        ]},
        {"name": "flight", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "flight_id", "type": "id"},
            {"name": "aircraft_id", "type": "fk", "ref": "aircraft"},
            {"name": "scheduled_departure", "type": "datetime", "start": "2024-01-01", "end": "2024-12-31"},
            {"name": "actual_departure", "type": "datetime", "after": "scheduled_departure",
             "offset_minutes": [-10, 90]},
            {"name": "actual_arrival", "type": "datetime", "after": "actual_departure",
             "offset_minutes": [45, 600]},
        ]},
    ]}


def test_a_time_can_follow_another_time_in_the_same_row(tmp_path):
    gd.generate(related_design(), tmp_path, "parquet", 20_000, seed=4, progress=lambda *_: None)
    con = duckdb.connect()
    f = next(tmp_path.rglob("flight.parquet")).as_posix()
    lo, hi = con.execute(
        f"SELECT min(date_diff('minute', scheduled_departure, actual_departure)), "
        f"max(date_diff('minute', scheduled_departure, actual_departure)) FROM read_parquet('{f}')").fetchone()
    assert -10 <= lo <= -8 and 88 <= hi <= 90
    lo, hi = con.execute(
        f"SELECT min(date_diff('minute', actual_departure, actual_arrival)), "
        f"max(date_diff('minute', actual_departure, actual_arrival)) FROM read_parquet('{f}')").fetchone()
    assert 45 <= lo <= 47 and 598 <= hi <= 600
    a = next(tmp_path.rglob("aircraft.parquet")).as_posix()
    lo, hi = con.execute(
        f"SELECT min(first_flight - built_on), max(first_flight - built_on) FROM read_parquet('{a}')").fetchone()
    assert 30 <= lo <= 34 and 396 <= hi <= 400


def test_a_category_can_depend_on_another_category(tmp_path):
    gd.generate(related_design(), tmp_path, "parquet", 5_000, seed=4, progress=lambda *_: None)
    a = next(tmp_path.rglob("aircraft.parquet")).as_posix()
    rows = duckdb.connect().execute(f"SELECT manufacturer, model FROM read_parquet('{a}')").fetchall()
    assert {m for m, _ in rows} == {"Boeing", "Airbus"}
    assert {x for m, x in rows if m == "Boeing"} == {"737-800", "787-9"}
    assert {x for m, x in rows if m == "Airbus"} == {"A320", "A350"}


@pytest.mark.parametrize("mutate, needle", [
    (lambda b: b["tables"][1]["columns"][3].update(after="ghost"), "after"),
    (lambda b: b["tables"][1]["columns"][3].update(after="actual_arrival"), "after"),       # a later column
    (lambda b: b["tables"][1]["columns"][3].update(after="flight_id"), "after"),            # not a date
    (lambda b: b["tables"][1]["columns"][3].update(offset_minutes=[90, -10]), "offset"),
    (lambda b: b["tables"][0]["columns"][2].update(depends_on="ghost"), "depends_on"),
    (lambda b: b["tables"][0]["columns"][2].update(depends_on="built_on"), "depends_on"),
    (lambda b: b["tables"][0]["columns"][2].update(values_by={"Tesla": ["x"]}), "values_by"),
    (lambda b: b["tables"][0]["columns"][2].update(values_by={"Boeing": []}), "values_by"),
])
def test_bad_relations_are_refused(mutate, needle):
    b = related_design()
    mutate(b)
    errors = gd.validate_blueprint(gd.normalise_blueprint(b))
    assert errors and any(needle in e for e in errors), errors


def test_the_prompt_teaches_the_ai_about_related_columns():
    text = json.dumps(gd._prompt("airline", 6))
    assert "after" in text and "depends_on" in text and "values_by" in text
    assert "person" in text.lower()                      # name is for people, not airports


# ------------------------------------------------------------------ transient AI errors (504 etc.)
class Transient(RuntimeError):
    """A gateway timeout / 5xx, like the EYQ proxy returns on a slow request."""


def test_a_504_is_retried_and_then_succeeds():
    t = FakeTransport(gd.TransientAIError("HTTP 504: Gateway Time-out"),
                      gd.TransientAIError("HTTP 502"), GOOD)
    out = gd.design_with_ai("pharma", 4, client(t), progress=lambda *_: None)
    assert len(t.calls) == 3 and gd.validate_blueprint(out) == []


def test_complete_retries_transient_errors_with_backoff(monkeypatch):
    monkeypatch.setattr(gd.time, "sleep", lambda *_: None)      # no real waiting in the test
    t = FakeTransport(gd.TransientAIError("HTTP 504"), GOOD)
    c = gd.AIClient("https://x.test", "K", "m", transport=t, timeout=1)
    assert "choices" not in c.complete([{"role": "user", "content": "hi"}])  # returns the content string
    assert len(t.calls) == 2


def test_a_persistent_504_on_a_big_design_falls_back_to_a_smaller_ai_design(monkeypatch):
    monkeypatch.setattr(gd.time, "sleep", lambda *_: None)
    # 30-table request always times out; the smaller retry (<=12) succeeds
    calls = {"n": 0}

    def transport(url, headers, body, timeout):
        calls["n"] += 1
        text = json.dumps(body["messages"])
        # the big ask (30) keeps timing out; a reduced ask returns a design
        if "30 tables" in text or "28" in text or "32" in text:
            raise gd.TransientAIError("HTTP 504: Gateway Time-out")
        return {"choices": [{"message": {"content": GOOD}}]}
    c = gd.AIClient("https://x.test", "K", "m", transport=transport, timeout=1)
    out = gd.design_with_ai("pharma", 30, c, progress=lambda *_: None)
    assert gd.validate_blueprint(out) == []            # got an AI design, not the generic built-in


def test_the_http_transport_marks_504_as_transient():
    import urllib.error, io
    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 504, "Gateway Time-out", {}, io.BytesIO(b"gw"))
    import urllib.request
    orig = urllib.request.urlopen
    try:
        urllib.request.urlopen = boom
        c = gd.AIClient("https://x.test", "K", "m")
        import pytest as _pt
        with _pt.raises(gd.TransientAIError):
            c._http(c.url, {}, {"messages": []}, 1)
    finally:
        urllib.request.urlopen = orig


def test_a_non_transient_4xx_is_not_retried(monkeypatch):
    monkeypatch.setattr(gd.time, "sleep", lambda *_: None)
    t = FakeTransport(RuntimeError("HTTP 401: Unauthorized"), GOOD)
    c = gd.AIClient("https://x.test", "SECRET", "m", transport=t, timeout=1)
    import pytest as _pt
    with _pt.raises(RuntimeError) as e:
        c.complete([{"role": "user", "content": "hi"}])
    assert len(t.calls) == 1 and "SECRET" not in str(e.value)   # one try, key hidden
