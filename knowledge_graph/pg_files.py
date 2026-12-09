"""Files into Postgres — the replacement for DuckDB's `read_csv` & co.

The ingest code (``ontology/connect.py``, ``anydb``, ``rdf``) describes every
source as a file table function: ``read_csv('orders.csv', delim=',')``,
``read_parquet('t.parquet')``, ``read_json_auto(...)``, ``read_xlsx(...)``. On
the Postgres backend each such call is loaded once into a typed table in the
``stage`` schema (keyed by path + size + mtime + options) and the SQL is
rewritten to read that table. Reloading an unchanged file is free.

Types are inferred like DuckDB's reader: integer, decimal, boolean, date,
timestamp, otherwise text — and a column only gets a type when *every*
non-empty value fits it.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import threading
from pathlib import Path

import sqlglot
from sqlglot import exp

STAGE = "stage"
_FN = re.compile(r"\b(?:read_(csv_auto|csv|parquet|json_auto|ndjson_auto|ndjson|json|xlsx)|(delta)_scan)\s*\(",
                 re.IGNORECASE)
_LOCK = threading.Lock()
csv.field_size_limit(min(2 ** 31 - 1, 1 << 30))


def has_file_refs(sql: str) -> bool:
    return bool(_FN.search(sql or ""))


# ------------------------------------------------------------ option parsing
def _value(node: exp.Expression):
    """A literal option value: string, number, bool, chr(n), list or struct."""
    if isinstance(node, exp.Literal):
        return node.this if node.is_string else (float(node.this) if "." in node.this else int(node.this))
    if isinstance(node, exp.Boolean):
        return bool(node.this)
    if isinstance(node, exp.Null):
        return None
    if isinstance(node, (exp.Chr,)) or (isinstance(node, exp.Anonymous) and str(node.this).lower() == "chr"):
        arg = node.expressions[0] if node.expressions else node.this
        return chr(int(_value(arg)))
    if isinstance(node, exp.Array):
        return [_value(e) for e in node.expressions]
    if isinstance(node, exp.Struct):
        out = {}
        for e in node.expressions:
            if isinstance(e, (exp.PropertyEQ, exp.EQ, exp.Slice)):
                k, v = e.this, e.expression
                out[str(_value(k) if isinstance(k, exp.Literal) else k.name)] = _value(v)
        return out
    if isinstance(node, exp.Paren):
        return _value(node.this)
    return node.sql(dialect="duckdb")


def _call_parts(call_sql: str) -> tuple[str, list, dict]:
    """(function, positional args, keyword options) of one reader call."""
    tree = sqlglot.parse_one(f"SELECT * FROM {call_sql}", read="duckdb")
    fn = next((n for n in tree.walk() if isinstance(n, exp.Func)), None)
    if fn is None:
        raise ValueError(f"not a reader call: {call_sql[:80]}")
    m = _FN.search(call_sql)
    if m and m.group(2):
        fname = "delta_scan"
    else:
        fname = ("read_" + m.group(1)).lower() if m else "read_csv"
    args = list(fn.expressions) if isinstance(fn, exp.Anonymous) else (
        [fn.this] + list(fn.expressions) if fn.this is not None else list(fn.expressions))
    pos, opts = [], {}
    for a in args:
        if isinstance(a, (exp.EQ, exp.PropertyEQ)):
            opts[a.this.name.lower()] = _value(a.expression)
        else:
            pos.append(_value(a))
    return fname, pos, opts


def _balanced_end(sql: str, open_idx: int) -> int:
    depth, quote, i = 0, None, open_idx
    while i < len(sql):
        ch = sql[i]
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced reader call")


# ------------------------------------------------------------------ loading
def _sig(path: Path, fname: str, opts: dict) -> str:
    st = path.stat()
    raw = f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}|{fname}|{json.dumps(opts, sort_keys=True, default=str)}"
    return "f_" + hashlib.sha1(raw.encode()).hexdigest()[:20]


def _ident(name: str, used: dict) -> str:
    c = re.sub(r"\s+", " ", str(name)).strip() or "column"
    base, n = c, 1
    while c.lower() in used:
        n += 1
        c = f"{base}_{n}"
    used[c.lower()] = True
    return c


def _q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


_SWEPT: set = set()


def _ensure_stage(con) -> None:
    con.execute(f'CREATE SCHEMA IF NOT EXISTS "{STAGE}"')
    con.execute(f'CREATE TABLE IF NOT EXISTS "{STAGE}".files ('
                'name text PRIMARY KEY, path text, kind text, rows bigint, loaded_at timestamptz DEFAULT now())')
    if "swept" in _SWEPT:
        return
    _SWEPT.add("swept")
    # Once per process: drop staged copies whose source file is gone (e.g. the
    # temporary Parquet files the database connectors write).
    try:
        for name, path in con.execute(f'SELECT name, path FROM "{STAGE}".files').fetchall():
            if path and not Path(path).exists():
                con.execute(f'DROP TABLE IF EXISTS "{STAGE}"."{name}"')
                con.execute(f'DELETE FROM "{STAGE}".files WHERE name = %s', [name])
    except Exception:  # noqa: BLE001 - housekeeping never blocks a load
        pass


def load(con, call_sql: str) -> str:
    """Load the file a reader call names; return the staged table reference."""
    fname, pos, opts = _call_parts(call_sql)
    if not pos:
        raise ValueError(f"{fname}: no file given")
    target = pos[0]
    if fname == "delta_scan":
        paths = [Path(str(target))]
    elif isinstance(target, list):
        paths = [Path(p) for p in target]
    else:
        paths = [Path(p) for p in sorted(_glob(str(target)))]
    if not paths:
        raise FileNotFoundError(f"No files found that match the pattern \"{target}\"")
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(f"No files found that match the pattern \"{p}\"")
    name = "f_" + hashlib.sha1("|".join(_sig(p, fname, opts) for p in paths).encode()).hexdigest()[:20]
    ref = f'"{STAGE}"."{name}"'
    with _LOCK:
        _ensure_stage(con)
        con.execute("SELECT pg_advisory_lock(hashtext(%s))", [name])
        try:
            hit = con.execute(f'SELECT rows FROM "{STAGE}".files WHERE name = %s', [name]).fetchone()
            if hit:
                # Staged tables are unlogged: after a crash they are empty.
                ok = con.execute("SELECT to_regclass(%s) IS NOT NULL", [ref]).fetchone()[0] and (
                    not hit[0] or con.execute(f"SELECT 1 FROM {ref} LIMIT 1").fetchone())
                if ok:
                    return ref
                con.execute(f'DELETE FROM "{STAGE}".files WHERE name = %s', [name])
            if fname == "delta_scan":
                rows = _load_delta(con, name, paths[0])
            elif "parquet" in fname:
                rows = _load_parquet(con, name, paths)
            elif "xlsx" in fname:
                rows = _load_xlsx(con, name, paths[0], opts)
            elif "json" in fname:
                rows = _load_json(con, name, paths, opts)
            else:
                rows = _load_csv(con, name, paths, opts)
            # An older load of the same file (it changed since) is no longer
            # needed: drop it so the stage keeps one copy per file, not one
            # per version.
            for (old,) in con.execute(
                    f'SELECT name FROM "{STAGE}".files WHERE path = %s AND kind = %s AND name <> %s',
                    [str(paths[0]), fname, name]).fetchall():
                con.execute(f'DROP TABLE IF EXISTS "{STAGE}"."{old}"')
                con.execute(f'DELETE FROM "{STAGE}".files WHERE name = %s', [old])
            con.execute(f'INSERT INTO "{STAGE}".files (name, path, kind, rows) VALUES (%s, %s, %s, %s) '
                        'ON CONFLICT (name) DO NOTHING', [name, str(paths[0]), fname, rows])
        finally:
            con.execute("SELECT pg_advisory_unlock(hashtext(%s))", [name])
    return ref


def _glob(pattern: str) -> list[str]:
    import glob as _g
    if any(ch in pattern for ch in "*?["):
        return _g.glob(pattern, recursive=True)
    return [pattern]


def _create_text_table(con, name: str, cols: list[str]) -> None:
    con.execute(f'DROP TABLE IF EXISTS "{STAGE}"."{name}"')
    con.execute(f'CREATE UNLOGGED TABLE "{STAGE}"."{name}" (' + ", ".join(f"{_q(c)} text" for c in cols) + ")")


def _copy_rows(con, name: str, cols: list[str], rows) -> int:
    n = 0
    collist = ", ".join(_q(c) for c in cols)
    with con.cursor() as cur, cur.copy(f'COPY "{STAGE}"."{name}" ({collist}) FROM STDIN') as cp:
        for r in rows:
            cp.write_row(r)
            n += 1
    return n


# -- CSV ------------------------------------------------------------------
def _read_head(path: Path, size: int = 1 << 16) -> str:
    with path.open("rb") as fh:
        raw = fh.read(size)
    return raw.decode("utf-8-sig", errors="replace")


def _sniff(head: str, opts: dict) -> csv.Dialect:
    delim = opts.get("delim", opts.get("sep", opts.get("delimiter")))

    class D(csv.excel):
        pass
    if delim:
        D.delimiter = delim
    else:
        try:
            D.delimiter = csv.Sniffer().sniff(head, delimiters=",;\t|").delimiter
        except csv.Error:
            D.delimiter = "\t" if head.count("\t") > head.count(",") else ","
    q = opts.get("quote")
    if q == "" or q is None and opts.get("quote", "x") is None:
        D.quoting = csv.QUOTE_NONE
        D.quotechar = None
    elif q:
        D.quotechar = q
    if opts.get("escape"):
        D.escapechar = opts["escape"]
        D.doublequote = opts["escape"] == D.quotechar
    return D


_NUMERICISH = re.compile(r"^\s*-?\d+(\.\d+)?([eE][-+]?\d+)?\s*$")


def _has_header(first: list[str], rest: list[list[str]]) -> bool:
    """DuckDB's rule of thumb: a header when the first row is all text while a
    later row has a typed (numeric/date) value in the same column, or when every
    first-row value is a non-empty, distinct, non-numeric label."""
    if not first:
        return False
    if any(_NUMERICISH.match(v or "") for v in first):
        return False
    for row in rest[:20]:
        for i, v in enumerate(row[:len(first)]):
            if v and _NUMERICISH.match(v):
                return True
    return len(set(first)) == len(first) and all(v.strip() for v in first)


def _load_csv(con, name: str, paths: list[Path], opts: dict) -> int:
    head = _read_head(paths[0])
    dialect = _sniff(head, opts)
    sample = list(csv.reader(io.StringIO(head), dialect))[:40]
    if sample and head and not head.endswith("\n") and len(head) >= (1 << 16) - 1:
        sample = sample[:-1]                      # last sampled line may be cut
    header_opt = opts.get("header")
    if header_opt is None:
        header = _has_header(sample[0], sample[1:]) if sample else False
    else:
        header = bool(header_opt)
    width = max((len(r) for r in sample), default=0)
    names_opt = opts.get("names") or opts.get("column_names")
    cols_opt = opts.get("columns")
    if isinstance(cols_opt, dict) and cols_opt:
        names = list(cols_opt.keys())
    elif names_opt:
        names = list(names_opt)
    elif header and sample:
        used: dict = {}
        names = [_ident(h or f"column{i}", used) for i, h in enumerate(sample[0])]
    else:
        names = [f"column{i}" for i in range(width)]
    width = max(width, len(names))
    names += [f"column{i}" for i in range(len(names), width)]
    tolerant = bool(opts.get("ignore_errors"))
    skip = int(opts.get("skip", 0) or 0)

    _create_text_table(con, name, names)

    fast = _copy_csv_fast(con, name, names, paths, dialect, header, skip) if not tolerant else None
    if fast is not None:
        forced = {}
        if isinstance(cols_opt, dict):
            forced = {k: str(v) for k, v in cols_opt.items()}
        if opts.get("all_varchar"):
            forced = {c: "VARCHAR" for c in names}
        _type_columns(con, name, names, forced)
        return fast

    def rows():
        for p in paths:
            with p.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                reader = csv.reader(fh, dialect)
                for _ in range(skip):
                    next(reader, None)
                if header:
                    next(reader, None)
                for r in reader:
                    if not r or (len(r) == 1 and r[0] == "" ):
                        continue
                    if len(r) != width:
                        if not tolerant:
                            raise ValueError(
                                f"Error when sniffing file: line has {len(r)} fields, expected {width}")
                        continue              # ignore_errors: a malformed row is skipped
                    yield [None if v == "" else v for v in r]
    n = _copy_rows(con, name, names, rows())
    forced = {}
    if isinstance(cols_opt, dict):
        forced = {k: str(v) for k, v in cols_opt.items()}
    if opts.get("all_varchar"):
        forced = {c: "VARCHAR" for c in names}
    _type_columns(con, name, names, forced)
    return n


def _copy_csv_fast(con, name: str, names: list[str], paths: list[Path], dialect,
                   header: bool, skip: int) -> int | None:
    """Stream the file into Postgres's own CSV parser — many times faster than
    reading rows in Python. Returns the row count, or None when Postgres
    rejects the file (COPY is all-or-nothing, so nothing was inserted and the
    careful Python reader takes over)."""
    if (skip or len(paths) != 1 or getattr(dialect, "escapechar", None)
            or dialect.quoting == csv.QUOTE_NONE):
        return None
    delim = dialect.delimiter
    quote = dialect.quotechar or '"'
    if len(delim) != 1 or len(quote) != 1:
        return None
    collist = ", ".join(_q(c) for c in names)
    opts = (f"FORMAT csv, HEADER {'true' if header else 'false'}, "
            f"DELIMITER E'{_pg_char(delim)}', QUOTE E'{_pg_char(quote)}', ENCODING 'UTF8'")
    try:
        with con.cursor() as cur, cur.copy(
                f'COPY "{STAGE}"."{name}" ({collist}) FROM STDIN WITH ({opts})') as cp:
            for p in paths:
                with p.open("rb") as fh:
                    first = True
                    while True:
                        chunk = fh.read(1 << 20)
                        if not chunk:
                            break
                        if first and chunk.startswith(b"\xef\xbb\xbf"):
                            chunk = chunk[3:]              # UTF-8 BOM
                        first = False
                        cp.write(chunk)
        return int(con.execute(f'SELECT count(*) FROM "{STAGE}"."{name}"').fetchone()[0])
    except Exception:  # noqa: BLE001 - malformed for Postgres: fall back
        try:
            con.execute(f'TRUNCATE "{STAGE}"."{name}"')
        except Exception:  # noqa: BLE001
            pass
        return None


def _pg_char(ch: str) -> str:
    return {"\t": "\\t", "'": "\\'", "\\": "\\\\"}.get(ch, ch)


# -- type inference -------------------------------------------------------
_PATTERNS = {
    "bigint": r"^\s*[-+]?\d{1,18}\s*$",
    "double precision": r"^\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*$",
    "boolean": r"^\s*(true|false|TRUE|FALSE|True|False)\s*$",
    "date": r"^\s*\d{4}-\d{2}-\d{2}\s*$",
    "timestamp": r"^\s*\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?\s*$",
}
_FORCED = {"VARCHAR": "text", "TEXT": "text", "STRING": "text", "BIGINT": "bigint",
           "INTEGER": "bigint", "INT": "bigint", "DOUBLE": "double precision",
           "FLOAT": "double precision", "DATE": "date", "TIMESTAMP": "timestamp",
           "BOOLEAN": "boolean"}


def _type_columns(con, name: str, cols: list[str], forced: dict | None = None) -> None:
    """Give each text column the narrowest type every non-empty value fits."""
    forced = forced or {}
    todo = [c for c in cols if c not in forced]
    # Postgres allows at most 1664 output columns per query: profile in batches.
    if len(todo) > 200:
        for i in range(0, len(todo), 200):
            _type_columns(con, name, todo[i:i + 200])
        todo = []
    if todo:
        # 1. A sample says which type each column could be (cheap, in Python).
        order = ("bigint", "double precision", "boolean", "date", "timestamp")
        compiled = {t: re.compile(p) for t, p in _PATTERNS.items()}
        sel = ", ".join(_q(c) for c in todo)
        sample = con.execute(f'SELECT {sel} FROM "{STAGE}"."{name}" LIMIT 5000').fetchall()
        candidates: dict[str, list[str]] = {}
        for i, c in enumerate(todo):
            vals = [str(r[i]) for r in sample if r[i] is not None]
            if not vals:
                continue
            fits = [t for t in order if all(compiled[t].match(v) for v in vals)]
            if fits:
                candidates[c] = fits
        # 2. The whole column confirms the narrowest candidate - one pattern
        #    per column instead of five; a column failing it tries the next.
        chosen: dict[str, str] = {}
        pending = dict(candidates)
        while pending:
            parts = []
            for c, fits in pending.items():
                qc = _q(c)
                parts.append(f"count({qc})")
                parts.append(f"count(*) FILTER (WHERE {qc} ~ '{_PATTERNS[fits[0]]}')")
            row = con.execute(f'SELECT {", ".join(parts)} FROM "{STAGE}"."{name}"').fetchone()
            nxt = {}
            for i, (c, fits) in enumerate(pending.items()):
                nonnull, ok = row[2 * i], row[2 * i + 1]
                if nonnull and ok == nonnull:
                    chosen[c] = fits[0]
                elif len(fits) > 1:
                    nxt[c] = fits[1:]
            pending = nxt
        # 3. One ALTER rewrites the table once, not once per column.
        _alter_many(con, name, chosen)
    for c, t in forced.items():
        pg = _FORCED.get(str(t).upper().split("(")[0], None)
        if pg and pg != "text":
            _alter(con, name, c, pg)


def _alter_many(con, name: str, types: dict) -> None:
    if not types:
        return
    clauses = ", ".join(f"ALTER COLUMN {_q(c)} TYPE {t} USING trim({_q(c)})::{t}"
                        for c, t in types.items())
    try:
        con.execute(f'ALTER TABLE "{STAGE}"."{name}" {clauses}')
    except Exception:  # noqa: BLE001 - one value disagrees: column by column
        for c, t in types.items():
            _alter(con, name, c, t)


def _alter(con, name: str, col: str, pgtype: str) -> None:
    qc = _q(col)
    using = f"trim({qc})::{pgtype}"
    try:
        con.execute(f'ALTER TABLE "{STAGE}"."{name}" ALTER COLUMN {qc} TYPE {pgtype} USING {using}')
    except Exception:  # noqa: BLE001 - leave as text if a value disagrees
        pass


# -- Parquet --------------------------------------------------------------
def _arrow_pg(t) -> str:
    import pyarrow as pa
    if pa.types.is_boolean(t):
        return "boolean"
    if pa.types.is_integer(t):
        return "bigint"
    if pa.types.is_floating(t):
        return "double precision"
    if pa.types.is_decimal(t):
        return "numeric"
    if pa.types.is_timestamp(t):
        return "timestamp"
    if pa.types.is_date(t):
        return "date"
    if pa.types.is_nested(t):
        return "jsonb"          # jsonb, not json: it supports = / DISTINCT
    return "text"


def _cell(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, default=str)
    if isinstance(v, bytes):
        return v.decode("utf-8", errors="replace")
    return v


def _load_parquet(con, name: str, paths: list[Path]) -> int:
    import pyarrow.parquet as pq
    first = pq.read_schema(str(paths[0]))
    used: dict = {}
    cols = [_ident(f.name, used) for f in first]
    types = [_arrow_pg(f.type) for f in first]
    con.execute(f'DROP TABLE IF EXISTS "{STAGE}"."{name}"')
    con.execute(f'CREATE UNLOGGED TABLE "{STAGE}"."{name}" (' +
                ", ".join(f"{_q(c)} {t}" for c, t in zip(cols, types)) + ")")

    def rows():
        for p in paths:
            pf = pq.ParquetFile(str(p))
            for batch in pf.iter_batches(batch_size=50_000):
                data = batch.to_pydict()
                keys = list(data.keys())
                for i in range(batch.num_rows):
                    yield [_cell(data[k][i]) for k in keys]
    n = _copy_rows(con, name, cols, rows())
    # Text that is really dates/numbers (e.g. SQLite stores dates as text):
    # infer like the CSV reader; typed columns are left alone.
    text_cols = [c for c, t in zip(cols, types) if t == "text"]
    if text_cols:
        _type_columns(con, name, text_cols)
    return n


# -- Delta Lake -----------------------------------------------------------
def _load_delta(con, name: str, path: Path) -> int:
    """A Delta Lake table folder, read with the `deltalake` library."""
    from deltalake import DeltaTable
    table = DeltaTable(str(path)).to_pyarrow_table()
    used: dict = {}
    cols = [_ident(f.name, used) for f in table.schema]
    types = [_arrow_pg(f.type) for f in table.schema]
    con.execute(f'DROP TABLE IF EXISTS "{STAGE}"."{name}"')
    con.execute(f'CREATE UNLOGGED TABLE "{STAGE}"."{name}" (' +
                ", ".join(f"{_q(c)} {t}" for c, t in zip(cols, types)) + ")")

    def rows():
        for batch in table.to_batches(max_chunksize=50_000):
            data = batch.to_pydict()
            keys = list(data.keys())
            for i in range(batch.num_rows):
                yield [_cell(data[k][i]) for k in keys]
    return _copy_rows(con, name, cols, rows())


# -- JSON -----------------------------------------------------------------
def _load_json(con, name: str, paths: list[Path], opts: dict) -> int:
    records: list[dict] = []
    for p in paths:
        text = p.read_text(encoding="utf-8-sig", errors="replace").strip()
        if not text:
            continue
        if text.startswith("["):
            data = json.loads(text)
            records.extend(r if isinstance(r, dict) else {"json": r} for r in data)
        elif text.startswith("{") and "\n" not in text.strip():
            records.append(json.loads(text))
        else:
            for line in text.splitlines():
                line = line.strip()
                if line:
                    obj = json.loads(line)
                    records.append(obj if isinstance(obj, dict) else {"json": obj})
    used: dict = {}
    keys: list[str] = []
    for r in records:
        for k in r:
            if k.lower() not in used:
                used[k.lower()] = True
                keys.append(k)
    keys = keys or ["json"]
    _create_text_table(con, name, keys)

    def rows():
        for r in records:
            out = []
            for k in keys:
                v = r.get(k)
                if isinstance(v, (dict, list)):
                    v = json.dumps(v)
                elif isinstance(v, bool):
                    v = "true" if v else "false"
                out.append(None if v is None else str(v))
            yield out
    n = _copy_rows(con, name, keys, rows())
    _type_columns(con, name, keys)
    return n


# -- Excel ----------------------------------------------------------------
def _load_xlsx(con, name: str, path: Path, opts: dict) -> int:
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True, data_only=True)
    ws = wb[opts["sheet"]] if opts.get("sheet") in wb.sheetnames else wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    header = next(it, None) or []
    used: dict = {}
    cols = [_ident(h if h not in (None, "") else f"column{i}", used) for i, h in enumerate(header)]
    _create_text_table(con, name, cols)

    def rows():
        for r in it:
            if r is None or all(v is None for v in r):
                continue
            vals = list(r)[:len(cols)] + [None] * max(0, len(cols) - len(r))
            yield [None if v is None else (v.isoformat() if hasattr(v, "isoformat") else str(v)) for v in vals]
    n = _copy_rows(con, name, cols, rows())
    wb.close()
    _type_columns(con, name, cols)
    return n


# --------------------------------------------------------------- rewriting
def rewrite_file_refs(con, sql: str) -> str:
    """Replace each `read_*(...)` call in `sql` with its staged table."""
    out, pos = [], 0
    for m in list(_FN.finditer(sql)):
        if m.start() < pos:
            continue
        open_idx = sql.index("(", m.start())
        end = _balanced_end(sql, open_idx)
        call = sql[m.start():end + 1]
        out.append(sql[pos:m.start()])
        out.append(load(con, call))
        pos = end + 1
    out.append(sql[pos:])
    return "".join(out)


def drop_stage(url: str) -> None:
    import psycopg
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(f'DROP SCHEMA IF EXISTS "{STAGE}" CASCADE')


__all__ = ["has_file_refs", "rewrite_file_refs", "load", "STAGE", "drop_stage", os.__name__]
