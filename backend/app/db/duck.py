"""The reporting database on one embedded DuckDB file.

Office laptops cannot run Postgres or Docker, but ``pip install duckdb`` works.
This module gives the app's 41 call sites the small slice of the psycopg API
they use (``execute`` with ``%s`` params, dict rows, ``commit``/``rollback``,
``cursor().copy()``), so they run unchanged. Postgres-only statements are
translated (sqlglot) or ignored; the schema is built from the same Alembic
migrations as Postgres, so the two cannot drift.

Single tenant: row-level security is a Postgres feature, and one office
install has one tenant (``default``), so ``set_config`` is a no-op here.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
import threading
import types
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import duckdb

ROOT = Path(__file__).resolve().parents[3]
CATALOG = "strata_app"
_LOCK = threading.RLock()
_DBS: dict[str, "duckdb.DuckDBPyConnection"] = {}
_MIGRATIONS = Path(__file__).parent / "migrations" / "versions"
# 0001 needs Postgres extensions, 0007 is the AGE graph, 0008/0009 are roles and
# row-level security, 0010 is the pgvector index: none apply to an embedded file.
_SCHEMA_MIGRATIONS = ("0002_app_schema", "0003_ontology_schema", "0004_semantic_schema",
                      "0005_analytics_schema", "0006_semantic_views")


def enabled() -> bool:
    """True when the app should use the embedded database."""
    return (os.environ.get("STRATA_APP_DB") or "postgres").strip().lower() == "duckdb"


def path() -> Path:
    return Path(os.environ.get("STRATA_DB_PATH") or ROOT / "data" / "strata.duckdb")


def reset() -> None:
    """Close every open database (tests, and a changed STRATA_DB_PATH)."""
    with _LOCK:
        for con in _DBS.values():
            try:
                con.close()
            except Exception:  # noqa: BLE001
                pass
        _DBS.clear()


# ---- schema, built from the migrations -------------------------------------

class _Op:
    def __init__(self) -> None:
        self.sql: list[str] = []

    def execute(self, statement) -> None:
        self.sql.append(str(statement))


def _migration_sql(name: str) -> list[str]:
    """The statements a migration's upgrade() would run, without running them."""
    fake = types.ModuleType("alembic")
    op = _Op()
    fake.op = op  # type: ignore[attr-defined]
    namespace: dict = {"__name__": name}
    import sys
    saved = sys.modules.get("alembic")
    sys.modules["alembic"] = fake
    try:
        exec(compile((_MIGRATIONS / f"{name}.py").read_text(encoding="utf-8"), name, "exec"), namespace)
        namespace["upgrade"]()
    finally:
        if saved is not None:
            sys.modules["alembic"] = saved
        else:
            sys.modules.pop("alembic", None)
    return op.sql


_CREATE_TABLE = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.\"]+)", re.I)
_SERIAL = re.compile(r"(\w+)\s+BIGSERIAL\s+PRIMARY\s+KEY", re.I)


def _ddl(statement: str) -> list[str]:
    """One Postgres DDL statement as DuckDB statements (or none)."""
    text = statement.strip()
    if not text or text.upper().startswith("DO $$"):          # enum types: stored as TEXT
        return []
    out: list[str] = []
    table = _CREATE_TABLE.search(text)
    if table:
        base = table.group(1).replace('"', "").replace(".", "_")

        def serial(m: re.Match) -> str:
            seq = f"seq_{base}_{m.group(1)}"
            out.append(f"CREATE SEQUENCE IF NOT EXISTS {seq}")
            return f"{m.group(1)} BIGINT PRIMARY KEY DEFAULT nextval('{seq}')"
        text = _SERIAL.sub(serial, text)
    if table and base == "semantic_metric_definition":
        # columns the app adds later on Postgres (ALTER ... ADD COLUMN): present from the start here
        text = text.replace("(", "(dimension TEXT, dimension2 TEXT, ", 1)
    text = re.sub(r"\bvector\(\d+\)", "FLOAT[]", text, flags=re.I)
    text = re.sub(r"\bJSONB\b", "JSON", text, flags=re.I)
    text = re.sub(r"\bapproval_state\s+app\.approval_state\b", "approval_state TEXT", text, flags=re.I)
    # foreign keys are not enforced here (DuckDB cannot cascade); the app owns the order of writes
    text = re.sub(r"\s+REFERENCES\s+[\w.]+\s*\([^)]*\)(\s+ON\s+DELETE\s+CASCADE)?", "", text, flags=re.I)
    out.append(text)
    return out


_EXTRA_DDL = (
    # created by the app itself on Postgres (source_loader._ensure_registry); here up front
    "CREATE SCHEMA IF NOT EXISTS app",
    "CREATE TABLE IF NOT EXISTS app.data_source (source_id TEXT PRIMARY KEY, schema_name TEXT NOT NULL,"
    " origin TEXT, tables JSON NOT NULL DEFAULT '{}', loaded_at TIMESTAMPTZ NOT NULL DEFAULT now())",
    # the knowledge graph (Apache AGE on Postgres): concepts and their relations as two tables
    "CREATE SCHEMA IF NOT EXISTS graph",
    "CREATE TABLE IF NOT EXISTS graph.concept_node (cid TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS graph.concept_edge (from_cid TEXT NOT NULL, to_cid TEXT NOT NULL,"
    " predicate TEXT NOT NULL, source TEXT NOT NULL)",
)


def _ensure_schema(con) -> None:
    for name in _SCHEMA_MIGRATIONS:
        for statement in _migration_sql(name):
            for sql in _ddl(statement):
                con.execute(sql)
    for sql in _EXTRA_DDL:
        con.execute(sql)


def _base() -> "duckdb.DuckDBPyConnection":
    """One DuckDB instance per file in this process (a second ``connect`` to the
    same file with another configuration would be refused), shared by cursors."""
    target = path()
    key = str(target.resolve())
    with _LOCK:
        base = _DBS.get(key)
        if base is None:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Attached under a fixed name: DuckDB would otherwise name the catalog after the
            # file, and a file called app.duckdb would clash with the `app` schema.
            base = duckdb.connect(":memory:")
            base.execute(f"ATTACH '{key.replace(chr(92), '/').replace(chr(39), chr(39) * 2)}' AS {CATALOG}")
            base.execute(f"USE {CATALOG}")
            _ensure_schema(base)
            _DBS[key] = base
        return base


# ---- statements ------------------------------------------------------------

_IGNORED = re.compile(
    r"^\s*(?:SET\s+(?:LOCAL\s+|SESSION\s+)?(?:statement_timeout|idle_in_transaction_session_timeout|search_path)"
    r"|LOAD\s+'age'|GRANT\s|REVOKE\s|SELECT\s+set_config\()", re.I)
_VECTOR_DISTANCE = re.compile(r"([\w.]+)\s*<=>\s*(%s(?:::vector)?|\?(?:::vector)?|\w+)", re.I)
_PLACEHOLDER = re.compile(r"%%|%s")


def translate(sql: str, with_params: bool) -> str:
    """A Postgres statement as DuckDB SQL. Placeholders become ``?``."""
    text = _VECTOR_DISTANCE.sub(r"list_cosine_distance(\1, \2)", sql)
    text = re.sub(r"::vector\b", "::FLOAT[]", text, flags=re.I)
    if with_params:
        text = _PLACEHOLDER.sub(lambda m: "%" if m.group(0) == "%%" else "?", text)
    try:
        import sqlglot
        out = sqlglot.transpile(text, read="postgres", write="duckdb")[0]
        # sqlglot writes now() as a bare CURRENT_TIMESTAMP, which DuckDB reads as a
        # column name inside ON CONFLICT ... SET; the function call form is unambiguous
        return re.sub(r"\bCURRENT_TIMESTAMP\b(?!\s*\()", "now()", out)
    except Exception:  # noqa: BLE001 - statements sqlglot cannot parse are passed through
        return text


class _Column:
    __slots__ = ("name", "type_code")

    def __init__(self, name: str, type_code) -> None:
        self.name, self.type_code = name, type_code


class _Copy:
    """``cursor.copy("COPY t FROM STDIN ...")``: collect, then bulk-load on exit."""

    def __init__(self, cursor: "Cursor", sql: str) -> None:
        m = re.match(r"\s*COPY\s+(.+?)\s+FROM\s+STDIN\s*(.*)$", sql, re.I | re.S)
        if not m:
            raise ValueError(f"unsupported COPY statement: {sql[:80]}")
        self._cursor, self._table, self._options = cursor, m.group(1), m.group(2)
        self._csv = bool(re.search(r"FORMAT\s+csv", self._options, re.I))
        self._header = bool(re.search(r"HEADER\s+(true|on)", self._options, re.I))
        self._rows: list[list] = []
        self._bytes = io.BytesIO()

    def write(self, data: bytes | str) -> None:
        self._bytes.write(data if isinstance(data, bytes) else data.encode("utf-8"))

    def write_row(self, row) -> None:
        self._rows.append([None if v is None else str(v) for v in row])

    def __enter__(self) -> "_Copy":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None:
            return
        raw = self._bytes.getvalue()
        if self._rows:                       # row-by-row writes: serialise as csv
            buf = io.StringIO(newline="")
            writer = csv.writer(buf)
            for row in self._rows:
                writer.writerow(["\\N" if v is None else v for v in row])
            raw += buf.getvalue().encode("utf-8")
            header, nullstr = False, "\\N"
        else:
            header, nullstr = self._header, ""
        if not raw:
            return
        with tempfile.NamedTemporaryFile("wb", suffix=".csv", delete=False) as fh:
            fh.write(raw)
            name = fh.name
        try:
            quote_path = name.replace("\\", "/").replace("'", "''")
            self._cursor._con._raw().execute(
                f"COPY {self._table} FROM '{quote_path}' "
                f"(FORMAT csv, HEADER {'true' if header else 'false'}, NULL '{nullstr}', "
                f"QUOTE '\"', ESCAPE '\"')")
        finally:
            try:
                os.unlink(name)
            except OSError:
                pass


class Cursor:
    def __init__(self, con: "Connection") -> None:
        self._con = con
        self._result = None
        self._columns: list[_Column] = []
        self.rowcount = -1

    # -- execution --
    def execute(self, sql: str, params=None) -> "Cursor":
        self._columns = []
        self._result = None
        if _IGNORED.match(sql):
            return self
        text = translate(sql, params is not None)
        raw = self._con._raw()
        try:
            raw.execute(text, list(params) if params is not None else None)
        except duckdb.Error:
            self._con._failed = True
            raise
        desc = raw.description or []
        self._columns = [_Column(d[0], d[1]) for d in desc]
        self._result = raw if desc else None
        self.rowcount = -1
        return self

    def copy(self, sql: str) -> _Copy:
        return _Copy(self, sql)

    # -- results --
    @property
    def description(self):
        return self._columns or None

    def _shape(self, row):
        if row is None:
            return None
        values = [_decode(v, c) for v, c in zip(row, self._columns)]
        if self._con._dict_rows:
            return {c.name: v for c, v in zip(self._columns, values)}
        return tuple(values)

    def fetchone(self):
        return self._shape(self._result.fetchone()) if self._result is not None else None

    def fetchall(self):
        return [self._shape(r) for r in self._result.fetchall()] if self._result is not None else []

    def fetchmany(self, size: int = 100):
        return [self._shape(r) for r in self._result.fetchmany(size)] if self._result is not None else []

    def __iter__(self):
        return iter(self.fetchall())

    def close(self) -> None:
        self._result = None

    def __enter__(self) -> "Cursor":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def _decode(value, column: _Column):
    """JSON columns arrive as text from DuckDB; psycopg hands back Python objects."""
    if isinstance(value, str) and str(column.type_code).upper() == "JSON":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


class Connection:
    """A psycopg-shaped connection: one transaction, committed on a clean exit."""

    def __init__(self, dict_rows: bool = True) -> None:
        self._dict_rows = dict_rows
        self._duck = None
        self._open_txn = False
        self._failed = False

    def _raw(self):
        if self._duck is None:
            self._duck = _base().cursor()            # its own connection to the shared instance
            self._duck.execute(f"USE {CATALOG}")
        if not self._open_txn:
            self._duck.execute("BEGIN TRANSACTION")
            self._open_txn = True
        return self._duck

    def execute(self, sql: str, params=None) -> Cursor:
        return Cursor(self).execute(sql, params)

    def cursor(self) -> Cursor:
        return Cursor(self)

    def commit(self) -> None:
        if self._open_txn and self._duck is not None:
            self._duck.execute("COMMIT")
        self._open_txn = False

    def rollback(self) -> None:
        if self._open_txn and self._duck is not None:
            try:
                self._duck.execute("ROLLBACK")
            except duckdb.Error:
                pass
        self._open_txn = False

    def interrupt(self) -> None:
        if self._duck is not None:
            self._duck.interrupt()

    def close(self) -> None:
        self.rollback()
        if self._duck is not None:
            self._duck.close()
            self._duck = None


@contextmanager
def connect(*, readonly: bool = False, dict_rows: bool = True) -> Iterator[Connection]:
    """Same contract as ``psycopg.connect``: commit on exit, roll back on error.

    ``readonly`` never commits: the statement validator (``sql/validator.py``)
    is what limits that path to SELECTs over the curated views."""
    con = Connection(dict_rows=dict_rows)
    try:
        yield con
        if readonly:
            con.rollback()
        else:
            con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
