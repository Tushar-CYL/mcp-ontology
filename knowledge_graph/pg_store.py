"""The graph store on PostgreSQL — the same API as the DuckDB store.

One graph is one Postgres schema. Every table the graph owns (`nodes`, `edges`,
`classes`, the materialised `src_<slug>__<table>` copies, the registry) lives
flat in that schema, exactly as it lived flat in the DuckDB file, so the ~250
call sites that do ``graph.sql(...)`` / ``graph.con.execute(...)`` keep working.

The SQL those call sites write is DuckDB SQL. It is translated once per
distinct statement (sqlglot, plus the few rewrites below) and cached. Rows come
back as plain tuples, numerics as float and JSON as text — what DuckDB returned
— so callers do not change.

Unlike DuckDB, a Postgres connection queues concurrent calls instead of
refusing them, so the "connection is busy" class of error cannot happen.
"""

from __future__ import annotations

import hashlib
import os
import re
import threading
import uuid
from functools import lru_cache
from pathlib import Path

import psycopg
import sqlglot
from sqlglot import exp
from sqlglot.dialects.postgres import Postgres

import logging as _logging
_logging.getLogger("sqlglot").setLevel(_logging.ERROR)   # pass-through notices are expected

DEFAULT_URL = "postgresql://postgres:postgres@127.0.0.1:5434/strata_reporting"


def pg_url() -> str:
    return os.environ.get("STRATA_GRAPH_PG") or os.environ.get("DATABASE_URL") or DEFAULT_URL


def schema_for(path: str | Path | None) -> str:
    """The Postgres schema that holds the graph a DuckDB path used to name.

    Deterministic per path, so reopening the same "file" reopens the same
    graph; no path (an in-memory graph) gets a fresh, throw-away schema."""
    override = os.environ.get("STRATA_GRAPH_SCHEMA")
    if override and path is not None:
        return override
    if path is None:
        return f"g_mem_{uuid.uuid4().hex[:12]}"
    p = Path(path).expanduser().resolve()
    if p.stem.lower() == "platform" and p.parent.name.lower() == "graphs":
        return "graph"                      # the app's main graph
    stem = re.sub(r"[^a-z0-9]", "_", p.stem.lower())[:20] or "graph"
    digest = hashlib.sha1(str(p).lower().encode()).hexdigest()[:10]
    return f"g_{stem}_{digest}"


# ----------------------------------------------------------- compatibility
# Functions DuckDB has and Postgres does not. Created once per database in the
# `strata_compat` schema, which every graph connection has on its search_path.
_COMPAT = r"""
CREATE SCHEMA IF NOT EXISTS strata_compat;

CREATE OR REPLACE FUNCTION strata_compat.md5_number_lower(t text) RETURNS numeric
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT CASE WHEN v < 0 THEN v::numeric + 18446744073709551616 ELSE v::numeric END
  FROM (SELECT ('x' || substr(md5(t), 17, 16))::bit(64)::bigint AS v) s $$;

CREATE OR REPLACE FUNCTION strata_compat.md5_number(t text) RETURNS numeric
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT strata_compat.md5_number_lower(t) $$;

CREATE OR REPLACE FUNCTION strata_compat.contains(a text, b text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$ SELECT strpos(a, b) > 0 $$;

CREATE OR REPLACE FUNCTION strata_compat.hash(a anyelement) RETURNS bigint
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$ SELECT hashtextextended(a::text, 0) $$;

CREATE OR REPLACE FUNCTION strata_compat.try_double(t text) RETURNS double precision
LANGUAGE plpgsql IMMUTABLE AS $$ BEGIN RETURN t::double precision;
EXCEPTION WHEN others THEN RETURN NULL; END $$;

CREATE OR REPLACE FUNCTION strata_compat.try_bigint(t text) RETURNS bigint
LANGUAGE plpgsql IMMUTABLE AS $$ BEGIN RETURN t::numeric::bigint;
EXCEPTION WHEN others THEN RETURN NULL; END $$;

CREATE OR REPLACE FUNCTION strata_compat.try_numeric(t text) RETURNS numeric
LANGUAGE plpgsql IMMUTABLE AS $$ BEGIN RETURN t::numeric;
EXCEPTION WHEN others THEN RETURN NULL; END $$;

CREATE OR REPLACE FUNCTION strata_compat.try_date(t text) RETURNS date
LANGUAGE plpgsql STABLE AS $$ BEGIN RETURN t::date;
EXCEPTION WHEN others THEN RETURN NULL; END $$;

CREATE OR REPLACE FUNCTION strata_compat.try_timestamp(t text) RETURNS timestamp
LANGUAGE plpgsql STABLE AS $$ BEGIN RETURN t::timestamp;
EXCEPTION WHEN others THEN RETURN NULL; END $$;

CREATE OR REPLACE FUNCTION strata_compat.try_boolean(t text) RETURNS boolean
LANGUAGE plpgsql IMMUTABLE AS $$ BEGIN RETURN t::boolean;
EXCEPTION WHEN others THEN RETURN NULL; END $$;

CREATE OR REPLACE FUNCTION strata_compat.try_text(t text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$ SELECT t $$;

CREATE OR REPLACE FUNCTION strata_compat.regexp_extract(s text, p text, g int DEFAULT 0)
RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT coalesce(CASE WHEN g = 0 THEN (regexp_match(s, '(' || p || ')'))[1]
                       ELSE (regexp_match(s, p))[g] END, '') $$;

CREATE OR REPLACE FUNCTION strata_compat.typeof(a anyelement) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE pg_typeof(a)::text
    WHEN 'integer' THEN 'INTEGER' WHEN 'bigint' THEN 'BIGINT' WHEN 'smallint' THEN 'SMALLINT'
    WHEN 'double precision' THEN 'DOUBLE' WHEN 'real' THEN 'FLOAT' WHEN 'numeric' THEN 'DECIMAL'
    WHEN 'text' THEN 'VARCHAR' WHEN 'character varying' THEN 'VARCHAR' WHEN 'boolean' THEN 'BOOLEAN'
    WHEN 'date' THEN 'DATE' WHEN 'timestamp without time zone' THEN 'TIMESTAMP'
    WHEN 'json' THEN 'JSON' WHEN 'jsonb' THEN 'JSON'
    ELSE upper(pg_typeof(a)::text) END $$;

CREATE OR REPLACE FUNCTION strata_compat.typeof(a text) RETURNS text
LANGUAGE sql STABLE AS $$ SELECT 'VARCHAR' $$;

-- DuckDB url_encode: everything but A-Z a-z 0-9 - _ . ~ is %XX (UTF-8 bytes).
CREATE OR REPLACE FUNCTION strata_compat.url_encode(t text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT coalesce(string_agg(
           CASE WHEN b BETWEEN 48 AND 57 OR b BETWEEN 65 AND 90 OR b BETWEEN 97 AND 122
                     OR b IN (45, 46, 95, 126) THEN chr(b)
                ELSE '%' || upper(lpad(to_hex(b), 2, '0')) END, '' ORDER BY i), '')
  FROM (SELECT i, get_byte(bt, i) AS b
        FROM (SELECT convert_to(coalesce(t, ''), 'UTF8') AS bt) s,
             generate_series(0, length(convert_to(coalesce(t, ''), 'UTF8')) - 1) AS i) x $$;

-- DuckDB's json_array_length also accepts JSON stored as text.
CREATE OR REPLACE FUNCTION strata_compat.json_array_length(t text) RETURNS integer
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$ SELECT json_array_length(t::json) $$;

-- DuckDB rounds doubles; Postgres only rounds numeric.
CREATE OR REPLACE FUNCTION strata_compat.round(v double precision, d integer)
RETURNS double precision LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT round(v::numeric, d)::double precision $$;

-- DuckDB's catalogue table functions, scoped to the graph's own schema.
CREATE OR REPLACE FUNCTION strata_compat.duckdb_tables()
RETURNS TABLE(table_name text, schema_name text, database_name text, estimated_size bigint)
LANGUAGE sql STABLE AS $$
  SELECT c.relname::text, n.nspname::text, current_database()::text,
         greatest(c.reltuples, 0)::bigint
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p') $$;

CREATE OR REPLACE FUNCTION strata_compat.duckdb_views()
RETURNS TABLE(view_name text, schema_name text)
LANGUAGE sql STABLE AS $$
  SELECT c.relname::text, n.nspname::text
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = current_schema() AND c.relkind = 'v' $$;

CREATE OR REPLACE FUNCTION strata_compat.duckdb_databases()
RETURNS TABLE(database_name text) LANGUAGE sql STABLE AS $$
  SELECT NULL::text WHERE false $$;

CREATE OR REPLACE FUNCTION strata_compat.duckdb_columns()
RETURNS TABLE(table_name text, column_name text, data_type text, column_index int, schema_name text)
LANGUAGE sql STABLE AS $$
  SELECT c.table_name::text, c.column_name::text, upper(c.data_type)::text,
         c.ordinal_position::int, c.table_schema::text
  FROM information_schema.columns c WHERE c.table_schema = current_schema() $$;
"""

_COMPAT_DONE: set[str] = set()
# Graph schemas this process created, so a test session can drop exactly its
# own and never another process's (two test runs may share a database).
CREATED_SCHEMAS: set[tuple[str, str]] = set()
_COMPAT_LOCK = threading.Lock()


def _ensure_compat(con, url: str) -> None:
    with _COMPAT_LOCK:
        if url in _COMPAT_DONE:
            return
        # Several processes may create these at once; a lock serialises them.
        con.execute("SELECT pg_advisory_lock(7177001)")
        try:
            con.execute(_COMPAT)
        finally:
            con.execute("SELECT pg_advisory_unlock(7177001)")
        _COMPAT_DONE.add(url)


# ------------------------------------------------------------- translation
_TRY = {
    "DOUBLE": "try_double", "DOUBLE PRECISION": "try_double", "FLOAT": "try_double",
    "REAL": "try_double", "DECIMAL": "try_numeric", "NUMERIC": "try_numeric",
    "BIGINT": "try_bigint", "INT": "try_bigint", "INTEGER": "try_bigint",
    "SMALLINT": "try_bigint", "HUGEINT": "try_bigint", "UBIGINT": "try_bigint",
    "DATE": "try_date", "TIMESTAMP": "try_timestamp", "DATETIME": "try_timestamp",
    "BOOLEAN": "try_boolean", "BOOL": "try_boolean",
    "VARCHAR": "try_text", "TEXT": "try_text", "STRING": "try_text",
}


# TRY_CAST targets that can be guarded by a pattern instead of an exception.
# Patterns only admit values the cast is sure to accept.
_TRY_INLINE = {
    "TIMESTAMP": "timestamp", "DATETIME": "timestamp", "DATE": "date",
    "BIGINT": "bigint", "INTEGER": "bigint", "INT": "bigint", "SMALLINT": "bigint",
    "HUGEINT": "numeric", "UBIGINT": "numeric",
    "DOUBLE": "double precision", "FLOAT": "double precision", "REAL": "double precision",
    "DECIMAL": "numeric", "NUMERIC": "numeric", "BOOLEAN": "boolean", "BOOL": "boolean",
    "VARCHAR": "text", "TEXT": "text", "STRING": "text",
}


def _having_aliases(select: exp.Select) -> None:
    """DuckDB lets HAVING name a SELECT alias (`HAVING m IS NOT NULL`);
    Postgres does not. Substitute the aliased expression."""
    having = select.args.get("having")
    if not having:
        return
    aliases = {e.alias: e.this for e in select.expressions
               if isinstance(e, exp.Alias) and e.alias}
    if not aliases:
        return
    for col in list(having.find_all(exp.Column)):
        if not col.table and col.name in aliases:
            col.replace(aliases[col.name].copy())


def _hashed_distinct_counts(select: exp.Select) -> None:
    """COUNT(DISTINCT x) over one table → a hashed DISTINCT subquery.

    Postgres always sorts for COUNT(DISTINCT); DuckDB hashes. The equivalent
    `(SELECT count(*) FROM (SELECT DISTINCT x FROM t WHERE x IS NOT NULL) d)`
    lets Postgres hash too: same answer, about 4x faster on a million rows.
    Only for a plain single-table query without GROUP BY; anything else is
    left exactly as written."""
    if select.args.get("group") or select.args.get("joins") or not select.args.get("from"):
        return
    source = select.args["from"].this
    if not isinstance(source, (exp.Table, exp.Subquery)):
        return
    where = select.args.get("where")
    replaced = 0
    for count in list(select.find_all(exp.Count)):
        inner = count.this
        if not isinstance(inner, exp.Distinct) or len(inner.expressions) != 1:
            continue
        if count.find_ancestor(exp.Select) is not select:
            continue                                   # belongs to a nested query
        col = inner.expressions[0]
        conds = [exp.Not(this=exp.Is(this=col.copy(), expression=exp.Null()))]
        if where is not None:
            conds.append(where.this.copy())
        target = count
        parent = count.parent
        if isinstance(parent, exp.Filter):
            conds.append(parent.expression.this.copy())
            target = parent
        cond = conds[0]
        for extra in conds[1:]:
            cond = exp.And(this=cond, expression=exp.Paren(this=extra))
        sub = (exp.select(exp.Count(this=exp.Star()))
               .from_(exp.Subquery(this=exp.select(col.copy()).distinct().from_(source.copy())
                                    .where(cond), alias=exp.TableAlias(this=exp.to_identifier("_d")))))
        target.replace(exp.Subquery(this=sub))
        replaced += 1
    if not replaced:
        return
    # If every aggregate became a subquery, the outer query is no longer an
    # aggregate and would return one row per table row: drop its table so it
    # returns exactly one row, as the aggregate did.
    own_aggs = [a for e in select.expressions for a in e.find_all(exp.AggFunc)
                if a.find_ancestor(exp.Select) is select]
    if not own_aggs:
        select.set("from", None)
        select.set("where", None)


def _rewrite(node: exp.Expression) -> exp.Expression:
    """Turn DuckDB-only constructs into Postgres ones, on the parsed tree."""
    if isinstance(node, exp.Select):
        _hashed_distinct_counts(node)
        group = node.args.get("group")
        if group is not None and group.args.get("all"):
            # DuckDB GROUP BY ALL → group by every non-aggregate output column.
            positions = [exp.Literal.number(i + 1) for i, e in enumerate(node.expressions)
                         if not (e.unalias() if isinstance(e, exp.Alias) else e).find(exp.AggFunc)]
            node.set("group", exp.Group(expressions=positions) if positions else None)
        _having_aliases(node)
        return node
    if isinstance(node, exp.Column) and node.name.lower() == "rowid" and not node.this.quoted:
        # DuckDB's implicit row id → Postgres's physical row id.
        return exp.Column(this=exp.to_identifier("ctid"), table=node.args.get("table"))
    if isinstance(node, exp.Anonymous) and str(node.this).lower() == "mode" and node.expressions:
        # DuckDB mode(x) → Postgres ordered-set aggregate.
        return exp.WithinGroup(this=exp.Anonymous(this="mode", expressions=[]),
                               expression=exp.Order(expressions=[exp.Ordered(this=node.expressions[0])]))
    if isinstance(node, exp.Anonymous) and str(node.this).lower() in ("md5_number_lower", "md5_number"):
        # Node ids: Postgres's built-in 64-bit text hash (C, no numeric
        # arithmetic) instead of md5 → bit → numeric per row. Positive bigint.
        arg = exp.Cast(this=node.expressions[0], to=exp.DataType.build("text"))
        h = exp.Anonymous(this="hashtextextended", expressions=[arg, exp.Literal.number(0)])
        return exp.Paren(this=exp.BitwiseAnd(this=h, expression=exp.Literal.number(9223372036854775807)))
    if isinstance(node, exp.TryCast):
        target = node.to.sql(dialect="duckdb").upper().split("(")[0].strip()
        inline = _TRY_INLINE.get(target)
        # A literal would be cast while planning, before the guard runs; the
        # inline form is only for real column values.
        if inline and not node.this.find(exp.Column):
            inline = "text" if inline == "text" else None
        if inline:
            txt = exp.Cast(this=node.this, to=exp.DataType.build("text"))
            if inline == "text":
                return txt
            # Postgres 16+: pg_input_is_valid checks a value in C with no
            # exception block (each plpgsql EXCEPTION is a subtransaction,
            # per row). Same answer as DuckDB's TRY_CAST, at full speed.
            guard = exp.Anonymous(this="pg_input_is_valid",
                                  expressions=[txt.copy(), exp.Literal.string(inline)])
            cast = exp.Cast(this=txt.copy(), to=exp.DataType.build(inline))
            return exp.Case(ifs=[exp.If(this=guard, true=cast)])
        fn = _TRY.get(target)
        if fn:
            return exp.Anonymous(this=fn, expressions=[
                exp.Cast(this=node.this, to=exp.DataType.build("text"))])
        return exp.Cast(this=node.this, to=node.to)
    if isinstance(node, exp.Struct):
        # DuckDB struct literal {'k': v, ...} → a JSON object, which is what
        # every caller turns it into (to_json(...) / props).
        args: list[exp.Expression] = []
        for i, e in enumerate(node.expressions):
            if isinstance(e, (exp.PropertyEQ, exp.EQ, exp.Slice)):
                k = e.this
                key = k.this if isinstance(k, exp.Literal) else k.name
                args += [exp.Literal.string(str(key)), e.expression]
            else:
                args += [exp.Literal.string(f"v{i + 1}"), e]
        if len(args) <= 100:
            return exp.Anonymous(this="json_build_object", expressions=args)
        # Postgres caps a function at 100 arguments: build jsonb in chunks of
        # 50 pairs, merge with ||, and hand back json like the short form.
        parts = [exp.Anonymous(this="jsonb_build_object", expressions=args[i:i + 100])
                 for i in range(0, len(args), 100)]
        merged = parts[0]
        for p in parts[1:]:
            merged = exp.DPipe(this=merged, expression=p)
        return exp.Cast(this=exp.Paren(this=merged), to=exp.DataType.build("json"))
    if isinstance(node, (exp.ArgMax, exp.ArgMin)) or (
            isinstance(node, exp.Anonymous)
            and str(node.this).lower() in ("arg_max", "arg_min", "max_by", "min_by")):
        name = (str(node.this).lower() if isinstance(node, exp.Anonymous)
                else ("arg_max" if isinstance(node, exp.ArgMax) else "arg_min"))
        if isinstance(node, exp.Anonymous):
            val, by = node.expressions[0], node.expressions[1]
        else:
            val, by = node.this, node.expression
        desc = name in ("arg_max", "max_by")
        v = val.sql(dialect=_PgOut)
        o = by.sql(dialect=_PgOut)
        return sqlglot.parse_one(
            f"(ARRAY_AGG({v} ORDER BY {o} {'DESC' if desc else 'ASC'} NULLS LAST))[1]",
            read="postgres")
    if isinstance(node, exp.Anonymous) and str(node.this).lower() == "hash" or (
            type(node).__name__ in ("Hash", "MD5Digest") and False):
        parts = [exp.Cast(this=e, to=exp.DataType.build("text")) for e in node.expressions]
        joined = exp.Anonymous(this="concat_ws", expressions=[exp.Literal.string("\x1f")] + parts)
        return exp.Anonymous(this="hashtextextended", expressions=[joined, exp.Literal.number(0)])
    if isinstance(node, exp.GenerateSeries) and node.args.get("is_end_exclusive"):
        # DuckDB range(a, b) excludes b; Postgres generate_series includes it.
        end = node.args["end"]
        node = node.copy()
        node.set("end", exp.Sub(this=end, expression=exp.Literal.number(1)))
        node.set("is_end_exclusive", False)
        return node
    if isinstance(node, exp.IgnoreNulls):
        return node.this
    if isinstance(node, exp.AnyValue):
        return exp.Anonymous(this="any_value", expressions=[node.this])
    if isinstance(node, exp.ApproxDistinct):
        return exp.Count(this=exp.Distinct(expressions=[node.this]))
    if isinstance(node, exp.ArrayAgg) or (
            isinstance(node, exp.Anonymous) and str(node.this).lower() == "list"):
        return node if isinstance(node, exp.ArrayAgg) else exp.ArrayAgg(this=node.expressions[0])
    return node


class _PgOut(Postgres):
    class Generator(Postgres.Generator):
        TRANSFORMS = {
            **Postgres.Generator.TRANSFORMS,
            exp.ArrayAgg: lambda self, e: f"ARRAY_AGG({self.sql(e, 'this')})",
        }


_SKIP = re.compile(
    r"^\s*(SET\s+(memory_limit|temp_directory|threads|enable_progress_bar|preserve_insertion_order"
    r"|max_temp_directory_size|enable_object_cache)\b|INSTALL\b|LOAD\b|CHECKPOINT\b|FORCE\s+CHECKPOINT\b)",
    re.IGNORECASE)
_PRAGMA_INFO = re.compile(r"^\s*PRAGMA\s+table_info\(\s*'?\"?([^'\")]+)\"?'?\s*\)\s*;?\s*$", re.IGNORECASE)
_DESCRIBE = re.compile(r"^\s*DESCRIBE\s+(.+?)\s*;?\s*$", re.IGNORECASE | re.DOTALL)
_COPY_TO = re.compile(r"^\s*COPY\s*\((.*)\)\s*TO\s*'([^']+)'\s*(?:\((.*)\))?\s*;?\s*$",
                      re.IGNORECASE | re.DOTALL)
_UNLOGGED_DERIVED = re.compile(
    r'^(\s*CREATE\s+(?:OR\s+REPLACE\s+)?)TABLE\s+((?:IF\s+NOT\s+EXISTS\s+)?"?(?:src_|keyed_))',
    re.IGNORECASE)
_CREATE_OR_REPLACE_TABLE = re.compile(
    r"^\s*CREATE\s+(OR\s+REPLACE\s+)(?:TEMP\s+|TEMPORARY\s+|UNLOGGED\s+)?TABLE\s+(\"[^\"]+\"|[\w.]+)", re.IGNORECASE)
_EXCLUDE = re.compile(r"\*\s+EXCLUDE\s*\(([^)]*)\)", re.IGNORECASE)


def _percent_and_params(sql: str, has_args: bool) -> str:
    """`?` → `%s` outside literals; a literal `%` → `%%` when parameters are
    bound (psycopg would read it as a placeholder)."""
    out, i, n = [], 0, len(sql)
    quote = None
    while i < n:
        ch = sql[i]
        if quote:
            if ch == quote:
                if i + 1 < n and sql[i + 1] == quote:   # escaped quote
                    out.append(ch * 2); i += 2; continue
                quote = None
            if ch == "%" and has_args:
                out.append("%%"); i += 1; continue
            out.append(ch); i += 1; continue
        if ch in ("'", '"'):
            quote = ch; out.append(ch); i += 1; continue
        if ch == "?":
            out.append("%s"); i += 1; continue
        if ch == "%":
            if sql.startswith("%s", i):
                out.append("%s"); i += 2; continue
            out.append("%%" if has_args else "%"); i += 1; continue
        out.append(ch); i += 1
    return "".join(out)


@lru_cache(maxsize=8192)
def translate(sql: str) -> str:
    """DuckDB SQL → Postgres SQL (placeholders left as `?`)."""
    m = re.match(r"^\s*(EXPLAIN(?:\s+ANALYZE)?)\s+(.*)$", sql, re.IGNORECASE | re.DOTALL)
    if m:                       # sqlglot treats EXPLAIN as opaque: translate the query
        return f"{m.group(1)} {translate(m.group(2))}"
    try:
        trees = sqlglot.parse(sql, read="duckdb")
    except Exception:  # noqa: BLE001 - unparseable: send as is
        return sql
    parts = []
    for tree in trees:
        if tree is None:
            continue
        tree = tree.transform(_rewrite)
        parts.append(tree.sql(dialect=_PgOut))
    out = ";\n".join(parts) if parts else sql
    # sqlglot turns `?` into `%s`; put them back so one routine owns params.
    return out.replace("%s", "?")


# ------------------------------------------------------------------ cursor
class Result:
    """What DuckDB's ``execute`` returned: fetchable rows and a description."""

    def __init__(self, rows: list[tuple] | None, description):
        self._rows = rows or []
        self._i = 0
        self.description = description

    def fetchall(self) -> list[tuple]:
        rows, self._i = self._rows[self._i:], len(self._rows)
        return rows

    def fetchone(self):
        if self._i >= len(self._rows):
            return None
        row = self._rows[self._i]
        self._i += 1
        return row

    def fetchmany(self, size: int = 1) -> list[tuple]:
        rows = self._rows[self._i:self._i + size]
        self._i += len(rows)
        return rows

    def __iter__(self):
        return iter(self.fetchall())


def _numeric_as_float(con) -> None:
    import datetime as _dt

    from psycopg.types.datetime import DateLoader, TimestampLoader, TimestamptzLoader
    from psycopg.types.numeric import FloatLoader
    from psycopg.types.string import TextLoader

    # '-infinity' / 'infinity' are real values in the graph (an edge with no
    # date is valid for all time). DuckDB returned datetime.min/max for them;
    # psycopg refuses by default.
    class _InfTimestamp(TimestampLoader):
        def load(self, data):
            b = bytes(data)
            if b == b"-infinity":
                return _dt.datetime.min
            if b == b"infinity":
                return _dt.datetime.max
            return super().load(data)

    class _InfTimestamptz(TimestamptzLoader):
        def load(self, data):
            b = bytes(data)
            if b == b"-infinity":
                return _dt.datetime.min.replace(tzinfo=_dt.timezone.utc)
            if b == b"infinity":
                return _dt.datetime.max.replace(tzinfo=_dt.timezone.utc)
            return super().load(data)

    class _InfDate(DateLoader):
        def load(self, data):
            b = bytes(data)
            if b == b"-infinity":
                return _dt.date.min
            if b == b"infinity":
                return _dt.date.max
            return super().load(data)

    con.adapters.register_loader("timestamp", _InfTimestamp)
    con.adapters.register_loader("timestamptz", _InfTimestamptz)
    con.adapters.register_loader("date", _InfDate)
    con.adapters.register_loader("numeric", FloatLoader)
    # JSON comes back as text, as DuckDB returned it (callers json.loads it).
    con.adapters.register_loader("json", TextLoader)
    con.adapters.register_loader("jsonb", TextLoader)


class PgConnection:
    """DuckDB-connection-shaped wrapper over one psycopg connection."""

    def __init__(self, url: str, schema: str):
        self.url, self.schema = url, schema
        self._con = psycopg.connect(url, autocommit=True)
        _numeric_as_float(self._con)
        _ensure_compat(self._con, url)
        if not self._con.execute(
                "SELECT 1 FROM pg_namespace WHERE nspname = %s", [schema]).fetchone():
            self._con.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            CREATED_SCHEMAS.add((url, schema))
        self._con.execute(f'SET search_path TO "{schema}", strata_compat, public')
        # The graph's checks hash large key sets (`x IN (SELECT ...)`). With
        # Postgres's default 4 MB that falls back to a per-row plan: a query
        # that takes 0.2 s ran over a minute on CPG. 128 MB fits a laptop.
        try:
            wm = os.environ.get("STRATA_PG_WORK_MEM", "128MB")
            if re.fullmatch(r"\d+\s*(kB|MB|GB)", wm):
                self._con.execute(f"SET work_mem = '{wm}'")
        except Exception:  # noqa: BLE001
            pass
        self._last: Result | None = None
        self._lock = threading.RLock()

    # -- duckdb API ------------------------------------------------------
    def execute(self, sql: str, args=None):
        with self._lock:
            self._last = self._run(sql, args)
        return self

    def executemany(self, sql: str, seq):
        rows = [tuple(r) for r in seq]
        if not rows:
            return self
        q = _percent_and_params(translate(sql), True)
        with self._lock, self._con.cursor() as cur:
            cur.executemany(q, rows)
        self._last = Result([], None)
        return self

    def fetchall(self):
        return self._last.fetchall() if self._last else []

    def fetchone(self):
        return self._last.fetchone() if self._last else None

    def fetchmany(self, size: int = 1):
        return self._last.fetchmany(size) if self._last else []

    @property
    def description(self):
        return self._last.description if self._last else None

    def interrupt(self) -> None:
        """Cancel the running statement (DuckDB's interrupt, used for time limits)."""
        try:
            cancel = getattr(self._con, "cancel_safe", None) or self._con.cancel
            cancel()
        except Exception:  # noqa: BLE001 - nothing running
            pass

    def cursor(self) -> "PgConnection":
        return PgConnection(self.url, self.schema)

    def close(self) -> None:
        try:
            self._con.close()
        except Exception:  # noqa: BLE001
            pass

    def begin(self):
        self._con.execute("BEGIN")
        return self

    def commit(self):
        try:
            self._con.execute("COMMIT")
        except Exception:  # noqa: BLE001 - nothing open
            pass
        return self

    def rollback(self):
        try:
            self._con.execute("ROLLBACK")
        except Exception:  # noqa: BLE001
            pass
        return self

    # -- internals ---------------------------------------------------------
    def _run(self, sql: str, args) -> Result:
        text = (sql or "").strip()
        if not text or _SKIP.match(text):
            return Result([], None)
        m = _PRAGMA_INFO.match(text)
        if m:
            return self._table_info(m.group(1))
        m = _DESCRIBE.match(text)
        if m:
            return self._describe(m.group(1))
        if _EXCLUDE.search(text):
            text = self._expand_exclude(text)
        from knowledge_graph import pg_files
        if pg_files.has_file_refs(text):
            text = pg_files.rewrite_file_refs(self._con, text)
        if re.match(r"^\s*BEGIN(\s+TRANSACTION)?\s*;?\s*$", text, re.I):
            self._con.execute("BEGIN")
            return Result([], None)
        if re.match(r"^\s*(COMMIT|ROLLBACK|ABORT)\b", text, re.I):
            try:
                self._con.execute(text.split()[0].upper())
            except Exception:  # noqa: BLE001 - no transaction open
                pass
            return Result([], None)
        m = _COPY_TO.match(text)
        if m:
            return self._copy_to(m.group(1), m.group(2), m.group(3) or "", args)
        # Rebuildable copies of source data skip the write-ahead log (2-3x
        # faster bulk writes); the build re-creates them if they are ever lost.
        text = _UNLOGGED_DERIVED.sub(lambda m: f"{m.group(1)}UNLOGGED TABLE {m.group(2)}", text, count=1)
        m = _CREATE_OR_REPLACE_TABLE.match(text)
        if m:
            # DuckDB's CREATE OR REPLACE TABLE → drop, then create.
            self._con.execute(f"DROP TABLE IF EXISTS {m.group(2)}")
            text = text[:m.start(1)] + text[m.end(1):]
        params = list(args) if args else None
        # Postgres text cannot hold NUL (\x00); DuckDB could. Strip it so odd
        # input (e.g. "%00" in a URL) is just "not found", never a crash.
        if "\x00" in text:
            text = text.replace("\x00", "")
        if params:
            params = [p.replace("\x00", "") if isinstance(p, str) else p for p in params]
        q = _percent_and_params(translate(text), bool(params))
        with self._con.cursor() as cur:
            cur.execute(q, params)
            if cur.description is None:
                # DuckDB answers INSERT/UPDATE/DELETE with one row: the count.
                if re.match(r"^\s*(WITH\b.*?\)\s*)?(INSERT|UPDATE|DELETE)\b", q, re.I | re.S):
                    return Result([(max(cur.rowcount, 0),)], [("Count",)])
                return Result([], None)
            return Result([tuple(r) for r in cur.fetchall()], cur.description)

    def _copy_to(self, select: str, path: str, options: str, args) -> Result:
        """DuckDB `COPY (query) TO 'file' (...)`: the file is written here, on
        this machine, not inside the database server."""
        import csv as _csv
        opts: dict[str, str] = {}
        for part in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", options):
            kv = part.strip().split(None, 1)
            if kv:
                opts[kv[0].upper()] = (kv[1] if len(kv) > 1 else "true").strip().strip("'")
        fmt = opts.get("FORMAT", "csv").lower()
        res = self._run(select, args)
        cols = [d[0] for d in (res.description or [])]
        rows = res.fetchall()
        if fmt == "parquet":
            import pyarrow as pa
            import pyarrow.parquet as pq
            table = pa.table({c: [r[i] for r in rows] for i, c in enumerate(cols)})
            pq.write_table(table, path)
            return Result([(len(rows),)], [("Count",)])
        delim = opts.get("DELIMITER", opts.get("DELIM", opts.get("SEP", ",")))
        quote = opts.get("QUOTE", '"') or '"'
        header = opts.get("HEADER", "true").lower() not in ("false", "0", "off")

        def cell(v):
            if v is None:
                return ""
            if isinstance(v, bool):
                return "true" if v else "false"
            return v
        with open(path, "w", encoding="utf-8", newline="") as fh:
            w = _csv.writer(fh, delimiter=delim, quotechar=quote, lineterminator="\n")
            if header:
                w.writerow(cols)
            for r in rows:
                w.writerow([cell(v) for v in r])
        return Result([(len(rows),)], [("Count",)])

    def _table_info(self, table: str) -> Result:
        rows = self._con.execute(
            """SELECT c.ordinal_position - 1, c.column_name, upper(c.data_type),
                      c.is_nullable = 'NO', c.column_default,
                      EXISTS (SELECT 1 FROM information_schema.key_column_usage k
                              JOIN information_schema.table_constraints t
                                ON t.constraint_name = k.constraint_name
                               AND t.table_schema = k.table_schema
                              WHERE t.constraint_type = 'PRIMARY KEY'
                                AND k.table_schema = c.table_schema
                                AND k.table_name = c.table_name
                                AND k.column_name = c.column_name)
               FROM information_schema.columns c
               WHERE c.table_schema = %s AND c.table_name = %s
               ORDER BY c.ordinal_position""", [self.schema, table.strip()]).fetchall()
        return Result([(r[0], r[1], _duck_type(r[2]), r[3], r[4], r[5]) for r in rows], None)

    def _describe(self, target: str) -> Result:
        """(column_name, column_type, null, key, default, extra), like DuckDB."""
        body = target.strip()
        from knowledge_graph import pg_files
        if pg_files.has_file_refs(body):
            body = pg_files.rewrite_file_refs(self._con, body)
        if not body.upper().startswith(("SELECT", "WITH", "(")):
            body = f"SELECT * FROM {body}"
        q = _percent_and_params(translate(body), False)
        with self._con.cursor() as cur:
            cur.execute(f"SELECT * FROM ({q}) AS _d LIMIT 0")
            out = []
            for d in cur.description:
                tname = self._type_name(d.type_code)
                out.append((d.name, tname, "YES", None, None, None))
        return Result(out, None)

    _TYPES: dict[int, str] = {}

    def _type_name(self, oid: int) -> str:
        if oid not in self._TYPES:
            row = self._con.execute("SELECT format_type(%s, NULL)", [oid]).fetchone()
            self._TYPES[oid] = _duck_type(row[0] if row else "text")
        return self._TYPES[oid]

    def _expand_exclude(self, text: str) -> str:
        """`SELECT * EXCLUDE (a, b) FROM t` → the remaining columns of t."""
        def repl(m: re.Match) -> str:
            drop = {c.strip().strip('"').lower() for c in m.group(1).split(",") if c.strip()}
            tail = text[m.end():]
            fm = re.search(r"\bFROM\s+(\"?[\w.]+\"?)", tail, re.I)
            if not fm:
                return "*"
            table = fm.group(1).strip('"').split(".")[-1]
            cols = [r[0] for r in self._con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
                [self.schema, table]).fetchall()]
            keep = [c for c in cols if c.lower() not in drop]
            return ", ".join('"' + c.replace('"', '""') + '"' for c in keep) or "*"
        return _EXCLUDE.sub(repl, text, count=1)


_DUCK_TYPES = {
    "CHARACTER VARYING": "VARCHAR", "TEXT": "VARCHAR", "CHARACTER": "VARCHAR",
    "DOUBLE PRECISION": "DOUBLE", "REAL": "FLOAT", "NUMERIC": "DECIMAL",
    "TIMESTAMP WITHOUT TIME ZONE": "TIMESTAMP", "TIMESTAMP WITH TIME ZONE": "TIMESTAMP WITH TIME ZONE",
    "TIME WITHOUT TIME ZONE": "TIME", "BOOLEAN": "BOOLEAN", "INTEGER": "INTEGER",
    "BIGINT": "BIGINT", "SMALLINT": "SMALLINT", "DATE": "DATE", "JSON": "JSON", "JSONB": "JSON",
}


def _duck_type(pg_type: str) -> str:
    """Postgres type name → the name DuckDB would report."""
    t = (pg_type or "text").upper().split("(")[0].strip()
    return _DUCK_TYPES.get(t, t)


def drop_schema(url: str, schema: str) -> None:
    with psycopg.connect(url, autocommit=True) as con:
        con.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
