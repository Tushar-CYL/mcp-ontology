#!/usr/bin/env python3
"""Generate realistic, related data for ANY domain, from a few hundred rows to
tens of millions.

    python data_generator/generate_data.py

It asks you:

  1. which industry or domain (anything: pharma, airline operations, ...)
  2. how detailed the model should be (6 to 30 tables)
  3. how much data (tiny demo ... industry level, or your own number)
  4. what format (CSV, Parquet, DuckDB or SQLite)
  5. where to put it

Your AI model (the EYQ settings in .env) designs the tables and columns for the
domain; this program then writes the rows. Every foreign key points at a real
row, values follow their column's rules, and the same seed gives the same data.

Only Python and `duckdb` are needed. This file imports nothing else from Strata.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import getpass
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

try:
    import duckdb
except ImportError:                                   # pragma: no cover
    sys.exit("This tool needs duckdb:  pip install duckdb")

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- menus
SCALES = [          # key, label, rows in the largest table
    ("tiny", "Tiny demo", 1_000),
    ("small", "Small", 10_000),
    ("medium", "Medium", 100_000),
    ("large", "Large", 1_000_000),
    ("xlarge", "Very large", 10_000_000),
    ("industry", "Industry level", 50_000_000),
]
DETAILS = [         # key, label, tables
    ("compact", "Compact", 6),
    ("standard", "Standard", 12),
    ("rich", "Rich", 20),
    ("industry", "Industry model", 30),
]
FORMATS = [
    ("csv", "CSV files (one per table)"),
    ("parquet", "Parquet files (compact and fast)"),
    ("duckdb", "DuckDB database (one file)"),
    ("sqlite", "SQLite database (one file)"),
]

MAX_TABLES, MAX_COLUMNS, MAX_VALUES = 60, 40, 200
TYPES = {"id", "int", "decimal", "category", "name", "first_name", "last_name", "email", "phone",
         "city", "country", "address", "company", "text", "date", "datetime", "bool", "code",
         "fk", "derived"}
ALIASES = {
    "string": "text", "varchar": "text", "integer": "int", "bigint": "int", "number": "decimal",
    "float": "decimal", "double": "decimal", "money": "decimal", "currency": "decimal",
    "numeric": "decimal", "boolean": "bool", "foreign_key": "fk", "reference": "fk", "ref": "fk",
    "timestamp": "datetime", "pk": "id", "primary_key": "id", "key": "id", "enum": "category",
    "categorical": "category", "full_name": "name", "calculated": "derived", "formula": "derived",
    "percentage": "percent", "country_name": "country", "company_name": "company",
}


class DesignError(Exception):
    """The AI's design could not be turned into a valid data model."""


class TransientAIError(RuntimeError):
    """A temporary AI failure worth retrying: a gateway timeout (504), a bad
    gateway (502), unavailable (503), rate limit (429), or a network timeout."""


_TRANSIENT_CODES = ("502", "503", "504", "429", "408")


# ---------------------------------------------------------------- small helpers
def slug(text) -> str:
    out = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")[:40].strip("_")
    return out or "data"


def _ident(text, fallback="item") -> str:
    out = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    if not out:
        return fallback
    if out[0].isdigit():
        out = f"{fallback}_{out}"
    return out[:40]


def _folder(text) -> str:
    out = re.sub(r"[^A-Za-z0-9 _-]+", " ", str(text)).strip()
    return re.sub(r"\s+", " ", out)[:40].strip() or "Data"


def _q(text) -> str:
    """A SQL string literal. Single quotes doubled; nothing else is special in DuckDB."""
    return "'" + str(text).replace("\x00", "").replace("'", "''") + "'"


def _num(value, default):
    try:
        out = float(value)
        return out if math.isfinite(out) else default
    except (TypeError, ValueError):
        return default


def _date(value, default):
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return default


def load_env(path) -> dict:
    """KEY=value lines from a .env file ({} when there is none)."""
    out = {}
    try:
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def free_bytes(path) -> int:
    p = Path(path).resolve()
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:,.1f} TB"


def human_time(seconds: float) -> str:
    if seconds < 90:
        return f"{max(1, round(seconds))} seconds"
    if seconds < 5400:
        return f"{seconds / 60:.0f} minutes"
    return f"{seconds / 3600:.1f} hours"


# ================================================================ the design
def normalise_blueprint(bp: dict) -> dict:
    """Fix what is safely fixable (names, aliases, defaults) and leave the rest for
    ``validate_blueprint`` to refuse."""
    bp = copy.deepcopy(bp) if isinstance(bp, dict) else {}
    bp["domain"] = str(bp.get("domain") or "data").strip()[:80]
    bp["description"] = str(bp.get("description") or "").strip()[:400]
    tables = []
    for t in bp.get("tables") if isinstance(bp.get("tables"), list) else []:
        if not isinstance(t, dict):
            continue
        t = dict(t)
        t["name"] = _ident(t.get("name"), "table")
        t["group"] = _folder(t.get("group") or "Data")
        t["description"] = str(t.get("description") or "")[:300]
        cols = []
        for c in t.get("columns") if isinstance(t.get("columns"), list) else []:
            if not isinstance(c, dict):
                continue
            c = dict(c)
            c["name"] = _ident(c.get("name"), "col")
            kind = str(c.get("type") or "").strip().lower()
            kind = ALIASES.get(kind, kind)
            if kind == "percent":
                kind = "decimal"
                c.setdefault("min", 0)
                c.setdefault("max", 100)
                c.setdefault("decimals", 1)
            c["type"] = kind
            if kind == "fk" and "ref" in c:
                c["ref"] = _ident(c["ref"], "table")
            cols.append(c)
        t["columns"] = cols
        tables.append(t)
    bp["tables"] = tables
    for t in tables:
        if "rows_weight" not in t or _num(t.get("rows_weight"), None) is None:
            t["rows_weight"] = 0.5 if any(c.get("type") == "fk" for c in t["columns"]) else 0.05
        t["rows_weight"] = _num(t["rows_weight"], 0.1)
    return bp


def _pair(value) -> bool:
    return (isinstance(value, list) and len(value) == 2
            and all(_num(x, None) is not None for x in value) and value[0] <= value[1])


def _check_column(t: str, c: dict, errors: list, earlier_numeric: set, earlier: dict) -> None:
    where = f"{t}.{c.get('name')}"
    kind = c.get("type")
    if kind not in TYPES:
        errors.append(f"{where}: unknown type {kind!r}")
        return
    if kind in ("date", "datetime") and c.get("after") is not None:
        ref = earlier.get(c["after"])
        if ref is None or ref.get("type") != kind:
            errors.append(f"{where}: after must name an earlier {kind} column of the same table")
        key = "offset_days" if kind == "date" else "offset_minutes"
        if c.get(key) is not None and not _pair(c[key]):
            errors.append(f"{where}: {key} must be [min, max] with min not above max")
    if kind == "category" and c.get("depends_on") is not None:
        parent = earlier.get(c["depends_on"])
        by = c.get("values_by")
        if parent is None or parent.get("type") != "category":
            errors.append(f"{where}: depends_on must name an earlier category column of the same table")
        elif not (isinstance(by, dict) and by and all(
                isinstance(v, list) and 1 <= len(v) <= MAX_VALUES for v in by.values())):
            errors.append(f"{where}: values_by must map each parent value to a non-empty list of values")
        elif not {str(k) for k in by} <= {str(v) for v in parent.get("values") or []}:
            errors.append(f"{where}: values_by has keys that are not values of {c['depends_on']}")
    rate = _num(c.get("null_rate", 0), None)
    if rate is None or not 0 <= rate <= 0.9:
        errors.append(f"{where}: null_rate must be between 0 and 0.9")
    elif kind == "id" and rate:
        errors.append(f"{where}: an id column cannot have a null_rate")
    if kind == "category":
        values = c.get("values")
        if not isinstance(values, list) or not (1 <= len(values) <= MAX_VALUES):
            errors.append(f"{where}: category needs 1 to {MAX_VALUES} values")
        else:
            if c.get("weights") is not None:
                w = c["weights"]
                if not (isinstance(w, list) and len(w) == len(values)
                        and all(_num(x, 0) > 0 for x in w)):
                    errors.append(f"{where}: weights must be positive numbers, one per value")
    elif kind in ("int", "decimal"):
        lo, hi = _num(c.get("min", 0), None), _num(c.get("max", 1000), None)
        if lo is None or hi is None or lo > hi:
            errors.append(f"{where}: min must not exceed max")
        if kind == "decimal" and not 0 <= _num(c.get("decimals", 2), -1) <= 8:
            errors.append(f"{where}: decimals must be 0 to 8")
        if kind == "decimal" and not 0.1 <= _num(c.get("skew", 1), 0) <= 10:
            errors.append(f"{where}: skew must be between 0.1 and 10")
    elif kind in ("date", "datetime"):
        start = _date(c.get("start", "2019-01-01"), None)
        end = _date(c.get("end", "2025-12-31"), None)
        if start is None or end is None or start > end:
            errors.append(f"{where}: start must be a date before end (YYYY-MM-DD)")
    elif kind == "bool":
        if not 0 <= _num(c.get("p_true", 0.5), -1) <= 1:
            errors.append(f"{where}: p_true must be between 0 and 1")
    elif kind == "code":
        if not str(c.get("pattern", "??-####")).strip():
            errors.append(f"{where}: code needs a pattern like AB-####")
    elif kind == "derived":
        expr = str(c.get("expr") or "")
        if not expr or not re.fullmatch(r"[A-Za-z0-9_\s\.\+\-\*/\(\)]+", expr):
            errors.append(f"{where}: derived needs an expression with only column names, numbers and + - * / ( )")
        else:
            for ident in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expr):
                if ident not in earlier_numeric:
                    errors.append(f"{where}: expression uses unknown column {ident!r} "
                                  "(only earlier numeric columns of the same table)")
                    break
    if kind in ("int", "decimal", "derived"):
        earlier_numeric.add(c.get("name"))


def validate_blueprint(bp: dict) -> list[str]:
    """Reasons the design cannot be generated ([] when it can)."""
    errors: list[str] = []
    tables = bp.get("tables") if isinstance(bp, dict) else None
    if not isinstance(tables, list) or not tables:
        return ["the design needs at least one table"]
    if len(tables) > MAX_TABLES:
        errors.append(f"too many tables ({len(tables)}; at most {MAX_TABLES})")
    names = [t.get("name") for t in tables]
    seen = set()
    for n in names:
        if n in seen:
            errors.append(f"duplicate table {n}")
        seen.add(n)
    refs: dict[str, set] = {}
    for t in tables:
        tn = t.get("name")
        cols = t.get("columns") or []
        if not cols or len(cols) > MAX_COLUMNS:
            errors.append(f"{tn}: needs 1 to {MAX_COLUMNS} columns")
            continue
        if sum(1 for c in cols if c.get("type") == "id") != 1:
            errors.append(f"{tn}: needs exactly one id column")
        colnames, numeric, earlier = set(), set(), {}
        for c in cols:
            if c.get("name") in colnames:
                errors.append(f"{tn}: duplicate column {c.get('name')}")
            colnames.add(c.get("name"))
            _check_column(tn, c, errors, numeric, earlier)
            earlier[c.get("name")] = c
            if c.get("type") == "fk":
                ref = c.get("ref")
                if ref == tn:
                    errors.append(f"{tn}.{c.get('name')}: a table cannot reference itself")
                elif ref not in names:
                    errors.append(f"{tn}.{c.get('name')}: references unknown table {ref!r}")
                else:
                    refs.setdefault(tn, set()).add(ref)
    # cycles: every table must be reachable in dependency order
    done, pending = set(), {n: refs.get(n, set()) for n in names if n}
    while pending:
        ready = [n for n, deps in pending.items() if deps <= done]
        if not ready:
            errors.append("foreign key cycle between: " + ", ".join(sorted(pending)))
            break
        for n in ready:
            done.add(n)
            pending.pop(n)
    return errors


def ordered_tables(bp: dict) -> list[dict]:
    """Tables parents-first."""
    by_name = {t["name"]: t for t in bp["tables"]}
    deps = {t["name"]: {c["ref"] for c in t["columns"] if c["type"] == "fk"} for t in bp["tables"]}
    out, done = [], set()
    while len(out) < len(by_name):
        ready = [n for n in by_name if n not in done and deps[n] <= done]
        if not ready:
            raise DesignError("foreign key cycle")
        for n in ready:
            out.append(by_name[n])
            done.add(n)
    return out


# ---------------------------------------------------------------- sizes
def _weight(t: dict) -> float:
    w = _num(t.get("rows_weight"), None)
    if w is None:
        w = 0.5 if any(c.get("type") == "fk" for c in t.get("columns", [])) else 0.05
    return max(1e-6, w)


def plan_sizes(bp: dict, largest: int) -> dict[str, int]:
    """Rows per table: the biggest table gets ``largest``; the rest follow their weights."""
    largest = max(1, int(largest))
    tables = bp["tables"]
    top = max(_weight(t) for t in tables)
    floor_rows = min(largest, 4)
    return {t["name"]: max(floor_rows, 1, min(largest, round(largest * _weight(t) / top)))
            for t in tables}


_WIDTH = {"id": 10, "int": 6, "decimal": 8, "name": 14, "first_name": 7, "last_name": 8, "email": 30,
          "phone": 15, "city": 9, "country": 10, "address": 22, "company": 18, "date": 11,
          "datetime": 20, "bool": 5, "fk": 9, "derived": 9}


def _col_width(c: dict) -> int:
    kind = c.get("type")
    if kind == "category":
        vals = c.get("values") or ["x"]
        return int(sum(len(str(v)) for v in vals) / len(vals)) + 1
    if kind == "text":
        return int(_num(c.get("words", 6), 6)) * 6
    if kind == "code":
        return len(str(c.get("pattern", "??-####"))) + 1
    return _WIDTH.get(kind, 8)


def estimate(bp: dict, largest: int, fmt: str) -> dict:
    plan = plan_sizes(bp, largest)
    rows = sum(plan.values())
    cells = sum(plan[t["name"]] * len(t["columns"]) for t in bp["tables"])
    raw = sum(plan[t["name"]] * sum(_col_width(c) for c in t["columns"]) for t in bp["tables"])
    factor = {"csv": 1.0, "parquet": 0.22, "duckdb": 0.35, "sqlite": 1.1}.get(fmt, 1.0)
    speed = {"csv": 3_500_000, "parquet": 3_000_000, "duckdb": 3_500_000, "sqlite": 450_000}.get(fmt, 3_000_000)
    return {"rows": rows, "bytes": int(raw * factor), "seconds": max(1.0, cells / speed)}


# ================================================================ the AI
def _redact(text, secret) -> str:
    text = str(text)
    return text.replace(secret, "[key hidden]") if secret else text


class AIClient:
    """The chat-completions call your EYQ deployment expects:

        POST {endpoint}/openai/deployments/{model}/chat/completions?api-version=...
        header  api-key: <key>
        body    {"model", "messages", "max_completion_tokens"}
        reply   choices[0].message.content
    """

    def __init__(self, endpoint, api_key, model="gpt-5.2", api_version="2024-10-21",
                 timeout=240, transport=None):
        self.endpoint = str(endpoint or "").rstrip("/")
        self.api_key, self.model = str(api_key or ""), str(model or "gpt-5.2")
        self.api_version, self.timeout = str(api_version or "2024-10-21"), timeout
        self._transport = transport or self._http

    @property
    def url(self) -> str:
        return (f"{self.endpoint}/openai/deployments/{self.model}"
                f"/chat/completions?api-version={self.api_version}")

    @staticmethod
    def _http(url, headers, body, timeout):
        import socket
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            code = str(exc.code)
            detail = f"HTTP {code}: {exc.read().decode('utf-8', 'replace')[:200]}"
            if code in _TRANSIENT_CODES:
                raise TransientAIError(detail) from None
            raise RuntimeError(detail) from None
        except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
            raise TransientAIError(f"could not reach the AI: {exc}") from None

    def complete(self, messages, max_tokens=16000, *, retries=4, progress=None) -> str:
        body = {"model": self.model, "messages": messages, "max_completion_tokens": int(max_tokens)}
        headers = {"Content-Type": "application/json", "api-key": self.api_key}
        say = progress or (lambda *_: None)
        last = None
        for attempt in range(1, retries + 1):
            try:
                data = self._transport(self.url, headers, body, self.timeout)
                return str(data["choices"][0]["message"]["content"])
            except TransientAIError as exc:
                last = _redact(str(exc), self.api_key)
                if attempt < retries:
                    wait = min(2 ** attempt, 20)       # 2, 4, 8, 16s
                    say(f"  the AI was slow ({last[:80]}); retrying in {wait}s "
                        f"(try {attempt + 1} of {retries})")
                    time.sleep(wait)
            except Exception as exc:  # noqa: BLE001 - a real error (4xx, bad reply): do not retry
                raise RuntimeError(_redact(f"{type(exc).__name__}: {exc}", self.api_key)) from None
        raise TransientAIError(_redact(f"the AI kept timing out: {last}", self.api_key))


_SPEC = """Reply with ONE JSON object and nothing else:
{"domain": "...", "description": "one sentence",
 "tables": [
  {"name": "snake_case", "group": "Master data | Transactions | Reference | ...",
   "description": "what a row is", "rows_weight": 0.0-1.0,
   "columns": [ {"name": "snake_case", "type": "...", ...}, ... ]}
 ]}

Column types and their fields:
  id        the primary key; exactly one per table, the FIRST column.  optional: prefix ("CUST-"), width (7)
  fk        a foreign key to an EARLIER table's id.  ref: "table_name"; optional skew: true (some parents busier)
  int       min, max
  decimal   min, max, decimals (default 2), skew (default 1; 2-3 makes amounts right-skewed)
  category  values: [realistic values, 3-12 of them, most common first]; optional weights: [numbers]
            optional depends_on: "an earlier category column of this table" with
            values_by: {"parent value": [values that go with it], ...}   (e.g. model depends_on manufacturer,
            so a Boeing is only ever a 737 or a 787)
  name      a PERSON's name only (customers, staff, contacts). Do NOT use it for airports, products or places:
            use category/text/company for those.
  first_name, last_name, email, phone, city, country, address, company
  text      words: 4-12 (free text);  optional values: [phrases]
  date, datetime   start, end ("YYYY-MM-DD")
            OR after: "an earlier date/datetime column of this table" with offset_days: [min, max]
            (date) or offset_minutes: [min, max] (datetime). Use it so events happen in a real order
            (scheduled -> actual departure -> arrival; ordered -> shipped -> delivered).
  bool      p_true: 0-1
  code      pattern: "AB-####" (# is a digit, ? is a letter)
  derived   expr: arithmetic on EARLIER numeric columns of the same table, e.g. "quantity * unit_price";  decimals
Any column except id may have null_rate (0-0.9)."""


def _prompt(domain: str, tables: int) -> list[dict]:
    system = ("You design realistic relational data models for synthetic data in any industry. "
              "You know how real companies in each domain actually organise their data. "
              "Every domain gets its OWN vocabulary — never a generic retail shop model.")
    user = f"""Design a data model for the domain: {domain}

Make {tables} tables (give or take two) that a real organisation in this domain would keep.
Think like the industry: master data (the things), transactions (what happens, many rows),
and reference data (small code lists). Use the domain's real vocabulary for tables, columns and values.

Rules:
- Foreign keys may only point at tables defined EARLIER in the list (no cycles, no self-references).
- Give the busiest transaction table rows_weight 1.0; big master tables 0.05-0.3; small reference tables 0.0005-0.005.
- 6-14 columns per table. Mix categories (with realistic values), amounts (plausible ranges), dates (2019-2025), flags and ids.
- Include derived totals where the domain has them (e.g. line_total = quantity * unit_price).
- Table and column names: lowercase snake_case, no spaces.
- CRITICAL: invent names that belong to THIS domain only. Pharma → drug, patient, trial, adverse_event;
  airline → aircraft, flight_leg, booking; banking → account, ledger_entry, loan. Do NOT reuse
  retail/e-commerce names (customer, product, sales_order, order_line, shipment, payment, return_item)
  unless the domain itself is retail, commerce, CPG or e-commerce.

{_SPEC}"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(text).strip(), flags=re.S | re.M)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("the reply contained no JSON object")
    return json.loads(text[start:end + 1])


def design_with_ai(domain: str, tables: int, client, progress=print) -> dict:
    """Ask the AI for a design; if it is not valid, send it back once with the
    reasons. A large design that keeps timing out at the gateway is retried once
    with fewer tables (which the model returns faster) before giving up, so the
    user still gets an AI design rather than the generic built-in one."""
    key = getattr(client, "api_key", "")
    try:
        return _design(domain, tables, client, progress)
    except TransientAIError as exc:
        if tables > 12:
            progress(f"  the AI could not design {tables} tables in time; "
                     "trying a smaller model it can return faster")
            try:
                return _design(domain, 12, client, progress)
            except (TransientAIError, RuntimeError):
                pass
        raise DesignError(_redact(str(exc), key))
    except DesignError:
        raise
    except RuntimeError as exc:                 # a real AI failure (e.g. bad key): fall back
        raise DesignError(_redact(str(exc), key))


def _design(domain: str, tables: int, client, progress=print) -> dict:
    messages = _prompt(domain, tables)
    last = "no reply"
    for attempt in (1, 2):
        reply = client.complete(messages, progress=progress)     # transient errors retried inside
        try:
            bp = normalise_blueprint(_extract_json(reply))
            problems = validate_blueprint(bp)
            if not problems and len(bp["tables"]) < min(4, tables):
                problems = [f"design at least {min(4, tables)} tables"]
        except (ValueError, KeyError) as exc:
            bp, problems = None, [f"your reply was not valid JSON ({exc})"]
        if not problems:
            return bp
        last = "; ".join(problems[:6])
        progress(f"  the design had problems, asking the AI to fix them: {last[:200]}")
        messages = messages + [
            {"role": "assistant", "content": str(reply)[:6000]},
            {"role": "user", "content": "That design cannot be used because: " + "; ".join(problems[:12])
             + "\nReturn the full corrected JSON object only."}]
    raise DesignError(f"the AI could not produce a usable design: {last}")


# ---------------------------------------------------------------- the offline design
def _cat(name, values, **kw):
    return {"name": name, "type": "category", "values": values, **kw}


def _domain_pack(domain: str) -> str:
    """Pick a built-in industry pack from the domain text (stable per phrase)."""
    d = (domain or "").lower()
    rules = [
        (("pharma", "biotech", "clinical", "drug", "life science", "life sciences",
          "pharmac", "oncolog", "therapeut"), "pharma"),
        (("airline", "aviation", "airport", "flight", "aircraft"), "airline"),
        (("bank", "financ", "insur", "lending", "credit", "fintech", "wealth"), "banking"),
        (("hospital", "health", "clinic", "patient", "medical", "ehr", "care"), "healthcare"),
        (("logistics", "warehouse", "freight", "shipping", "supply chain", "transport"), "logistics"),
        (("telecom", "mobile", "network", "broadband", "5g", "subscriber"), "telecom"),
        (("universit", "school", "education", "student", "campus", "college"), "education"),
        (("retail", "commerce", "e-commerce", "ecommerce", "shop", "cpg", "fmcg",
          "consumer goods", "grocery", "store"), "retail"),
    ]
    for keys, kind in rules:
        if any(k in d for k in keys):
            return kind
    kinds = ("pharma", "airline", "banking", "healthcare", "logistics", "telecom",
             "education", "retail")
    h = int(hashlib.sha1(d.encode("utf-8")).hexdigest(), 16)
    return kinds[h % len(kinds)]


def _pack_retail() -> list[dict]:
    return [
        {"name": "region", "group": "Reference", "rows_weight": 0.0005, "columns": [
            {"name": "region_id", "type": "id", "prefix": "RG-", "width": 3},
            _cat("region_name", ["North", "South", "East", "West", "Central", "International"]),
            {"name": "country", "type": "country"}]},
        {"name": "product_category", "group": "Reference", "rows_weight": 0.0008, "columns": [
            {"name": "category_id", "type": "id", "prefix": "CAT-", "width": 3},
            _cat("category_name", ["Standard", "Premium", "Economy", "Seasonal", "Bundle", "Service"]),
            _cat("department", ["A", "B", "C", "D"])]},
        {"name": "customer", "group": "Master data", "rows_weight": 0.08, "columns": [
            {"name": "customer_id", "type": "id", "prefix": "C", "width": 7},
            {"name": "customer_name", "type": "company"},
            {"name": "contact_name", "type": "name"},
            {"name": "email", "type": "email", "null_rate": 0.03},
            {"name": "phone", "type": "phone", "null_rate": 0.1},
            {"name": "city", "type": "city"},
            {"name": "region_id", "type": "fk", "ref": "region"},
            _cat("segment", ["Small business", "Mid-market", "Enterprise", "Consumer"], weights=[5, 3, 1.5, 6]),
            {"name": "customer_since", "type": "date", "start": "2016-01-01", "end": "2025-06-30"},
            {"name": "is_active", "type": "bool", "p_true": 0.86}]},
        {"name": "product", "group": "Master data", "rows_weight": 0.02, "columns": [
            {"name": "product_id", "type": "id", "prefix": "P", "width": 6},
            {"name": "sku", "type": "code", "pattern": "??-####-?"},
            {"name": "product_name", "type": "text", "words": 3},
            {"name": "category_id", "type": "fk", "ref": "product_category"},
            {"name": "list_price", "type": "decimal", "min": 2, "max": 2500, "skew": 2.8},
            {"name": "unit_cost", "type": "decimal", "min": 1, "max": 1500, "skew": 2.8},
            _cat("status", ["Active", "Active", "Discontinued", "New"], weights=[8, 1, 1, 2]),
            {"name": "launched_on", "type": "date", "start": "2015-01-01", "end": "2025-03-31"}]},
        {"name": "sales_order", "group": "Transactions", "rows_weight": 0.35, "columns": [
            {"name": "order_id", "type": "id", "prefix": "SO-", "width": 9},
            {"name": "customer_id", "type": "fk", "ref": "customer", "skew": True},
            {"name": "ordered_at", "type": "datetime", "start": "2022-01-01", "end": "2025-06-30"},
            _cat("channel", ["Online", "Store", "Partner", "Phone"], weights=[5, 3, 2, 1]),
            _cat("status", ["Delivered", "Shipped", "Processing", "Cancelled"], weights=[12, 3, 2, 1]),
            {"name": "discount_pct", "type": "decimal", "min": 0, "max": 25, "decimals": 1, "skew": 3}]},
        {"name": "order_line", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "line_id", "type": "id"},
            {"name": "order_id", "type": "fk", "ref": "sales_order"},
            {"name": "product_id", "type": "fk", "ref": "product", "skew": True},
            {"name": "quantity", "type": "int", "min": 1, "max": 20},
            {"name": "unit_price", "type": "decimal", "min": 2, "max": 2500, "skew": 2.8},
            {"name": "line_total", "type": "derived", "expr": "quantity * unit_price", "decimals": 2}]},
        {"name": "payment", "group": "Transactions", "rows_weight": 0.3, "columns": [
            {"name": "payment_id", "type": "id", "prefix": "PAY-", "width": 9},
            {"name": "order_id", "type": "fk", "ref": "sales_order"},
            {"name": "paid_at", "type": "datetime", "start": "2022-01-01", "end": "2025-07-31"},
            _cat("method", ["Card", "Bank transfer", "Invoice", "Cash"], weights=[6, 3, 2, 1]),
            {"name": "amount", "type": "decimal", "min": 5, "max": 9000, "skew": 3}]},
        {"name": "supplier", "group": "Master data", "rows_weight": 0.01, "columns": [
            {"name": "supplier_id", "type": "id", "prefix": "SUP-", "width": 5},
            {"name": "supplier_name", "type": "company"},
            {"name": "region_id", "type": "fk", "ref": "region"},
            _cat("rating", ["A", "B", "C"], weights=[5, 4, 1]),
            {"name": "lead_time_days", "type": "int", "min": 1, "max": 90}]},
        {"name": "employee", "group": "Master data", "rows_weight": 0.005, "columns": [
            {"name": "employee_id", "type": "id", "prefix": "E", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email"},
            {"name": "region_id", "type": "fk", "ref": "region"},
            _cat("role", ["Sales", "Support", "Operations", "Finance", "Management"], weights=[5, 4, 4, 2, 1]),
            {"name": "hired_on", "type": "date", "start": "2008-01-01", "end": "2025-05-31"}]},
        {"name": "shipment", "group": "Transactions", "rows_weight": 0.3, "columns": [
            {"name": "shipment_id", "type": "id", "prefix": "SH-", "width": 9},
            {"name": "order_id", "type": "fk", "ref": "sales_order"},
            {"name": "shipped_at", "type": "datetime", "start": "2022-01-02", "end": "2025-07-15"},
            _cat("carrier", ["FastShip", "BlueLine", "GlobalPost", "LocalCourier"], weights=[4, 3, 2, 1]),
            {"name": "weight_kg", "type": "decimal", "min": 0.1, "max": 80, "skew": 3}]},
        {"name": "return_item", "group": "Transactions", "rows_weight": 0.03, "columns": [
            {"name": "return_id", "type": "id", "prefix": "RT-", "width": 8},
            {"name": "line_id", "type": "fk", "ref": "order_line"},
            _cat("reason", ["Damaged", "Wrong item", "Not needed", "Late delivery", "Quality"], weights=[3, 2, 4, 2, 1]),
            {"name": "returned_on", "type": "date", "start": "2022-02-01", "end": "2025-08-15"},
            {"name": "refund_amount", "type": "decimal", "min": 2, "max": 2500, "skew": 2.8}]},
        {"name": "store_location", "group": "Reference", "rows_weight": 0.002, "columns": [
            {"name": "location_id", "type": "id", "prefix": "LOC-", "width": 4},
            {"name": "location_name", "type": "city"},
            {"name": "region_id", "type": "fk", "ref": "region"},
            _cat("kind", ["Warehouse", "Store", "Office", "Service centre"])]},
    ]


def _pack_pharma() -> list[dict]:
    return [
        {"name": "therapeutic_area", "group": "Reference", "rows_weight": 0.0004, "columns": [
            {"name": "area_id", "type": "id", "prefix": "TA-", "width": 3},
            _cat("area_name", ["Oncology", "Cardiology", "Immunology", "Infectious disease", "Neurology", "Metabolic"]),
            {"name": "description", "type": "text", "words": 6}]},
        {"name": "molecule", "group": "Master data", "rows_weight": 0.004, "columns": [
            {"name": "molecule_id", "type": "id", "prefix": "MOL-", "width": 5},
            {"name": "molecule_name", "type": "text", "words": 2},
            {"name": "area_id", "type": "fk", "ref": "therapeutic_area"},
            _cat("modality", ["Small molecule", "Biologic", "Cell therapy", "Vaccine"], weights=[5, 3, 1, 1]),
            _cat("development_stage", ["Discovery", "Preclinical", "Phase I", "Phase II", "Phase III", "Approved"],
                 weights=[2, 2, 2, 2, 2, 3])]},
        {"name": "site", "group": "Reference", "rows_weight": 0.002, "columns": [
            {"name": "site_id", "type": "id", "prefix": "SITE-", "width": 4},
            {"name": "site_name", "type": "company"},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"},
            _cat("site_type", ["Hospital", "Clinic", "Academic", "CRO"], weights=[5, 3, 2, 2])]},
        {"name": "investigator", "group": "Master data", "rows_weight": 0.008, "columns": [
            {"name": "investigator_id", "type": "id", "prefix": "INV-", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email"},
            {"name": "site_id", "type": "fk", "ref": "site"},
            _cat("specialty", ["Oncology", "Cardiology", "Immunology", "General", "Neurology"], weights=[3, 2, 2, 2, 1])]},
        {"name": "clinical_trial", "group": "Master data", "rows_weight": 0.01, "columns": [
            {"name": "trial_id", "type": "id", "prefix": "CT-", "width": 6},
            {"name": "protocol_code", "type": "code", "pattern": "PROT-????-####"},
            {"name": "molecule_id", "type": "fk", "ref": "molecule"},
            _cat("phase", ["I", "II", "III", "IV"], weights=[2, 3, 4, 1]),
            _cat("status", ["Recruiting", "Active", "Completed", "Terminated"], weights=[3, 4, 4, 1]),
            {"name": "started_on", "type": "date", "start": "2018-01-01", "end": "2025-06-01"}]},
        {"name": "patient", "group": "Master data", "rows_weight": 0.12, "columns": [
            {"name": "patient_id", "type": "id", "prefix": "PT-", "width": 7},
            {"name": "year_of_birth", "type": "int", "min": 1935, "max": 2005},
            _cat("sex", ["F", "M", "Other"], weights=[10, 10, 1]),
            {"name": "site_id", "type": "fk", "ref": "site"},
            {"name": "enrolled_on", "type": "date", "start": "2019-01-01", "end": "2025-08-01"},
            {"name": "is_active", "type": "bool", "p_true": 0.82}]},
        {"name": "trial_enrollment", "group": "Transactions", "rows_weight": 0.35, "columns": [
            {"name": "enrollment_id", "type": "id", "prefix": "ENR-", "width": 8},
            {"name": "trial_id", "type": "fk", "ref": "clinical_trial", "skew": True},
            {"name": "patient_id", "type": "fk", "ref": "patient", "skew": True},
            {"name": "investigator_id", "type": "fk", "ref": "investigator"},
            {"name": "enrolled_at", "type": "datetime", "start": "2019-02-01", "end": "2025-08-15"},
            _cat("arm", ["Treatment", "Control", "Open label"], weights=[5, 4, 1])]},
        {"name": "adverse_event", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "event_id", "type": "id", "prefix": "AE-", "width": 9},
            {"name": "enrollment_id", "type": "fk", "ref": "trial_enrollment"},
            _cat("severity", ["Mild", "Moderate", "Severe", "Life-threatening"], weights=[6, 3, 1.5, 0.5]),
            _cat("outcome", ["Resolved", "Ongoing", "Recovered with sequelae", "Fatal"], weights=[7, 3, 1, 0.2]),
            {"name": "onset_at", "type": "datetime", "start": "2019-03-01", "end": "2025-09-01"},
            {"name": "related_to_drug", "type": "bool", "p_true": 0.35}]},
        {"name": "lab_result", "group": "Transactions", "rows_weight": 0.8, "columns": [
            {"name": "result_id", "type": "id", "prefix": "LAB-", "width": 9},
            {"name": "enrollment_id", "type": "fk", "ref": "trial_enrollment"},
            _cat("analyte", ["ALT", "AST", "Creatinine", "Hemoglobin", "WBC", "Platelets"], weights=[2, 2, 2, 2, 2, 2]),
            {"name": "value_num", "type": "decimal", "min": 0.1, "max": 400, "skew": 2},
            {"name": "measured_at", "type": "datetime", "start": "2019-03-01", "end": "2025-09-01"}]},
        {"name": "drug_batch", "group": "Master data", "rows_weight": 0.02, "columns": [
            {"name": "batch_id", "type": "id", "prefix": "BAT-", "width": 6},
            {"name": "molecule_id", "type": "fk", "ref": "molecule"},
            {"name": "lot_code", "type": "code", "pattern": "LOT-####??"},
            {"name": "manufactured_on", "type": "date", "start": "2018-01-01", "end": "2025-05-01"},
            {"name": "expiry_on", "type": "date", "start": "2024-01-01", "end": "2028-12-31"}]},
        {"name": "batch_dispense", "group": "Transactions", "rows_weight": 0.4, "columns": [
            {"name": "dispense_id", "type": "id", "prefix": "DSP-", "width": 8},
            {"name": "batch_id", "type": "fk", "ref": "drug_batch"},
            {"name": "enrollment_id", "type": "fk", "ref": "trial_enrollment"},
            {"name": "units", "type": "int", "min": 1, "max": 12},
            {"name": "dispensed_at", "type": "datetime", "start": "2019-04-01", "end": "2025-09-01"}]},
        {"name": "regulatory_submission", "group": "Transactions", "rows_weight": 0.05, "columns": [
            {"name": "submission_id", "type": "id", "prefix": "REG-", "width": 6},
            {"name": "trial_id", "type": "fk", "ref": "clinical_trial"},
            _cat("authority", ["FDA", "EMA", "MHRA", "PMDA", "CDSCO"], weights=[4, 3, 1, 1, 1]),
            _cat("submission_type", ["IND", "NDA", "BLA", "CTA", "Variation"], weights=[3, 2, 1, 2, 2]),
            {"name": "submitted_on", "type": "date", "start": "2019-01-01", "end": "2025-08-01"}]},
    ]


def _pack_airline() -> list[dict]:
    return [
        {"name": "airport", "group": "Reference", "rows_weight": 0.002, "columns": [
            {"name": "airport_id", "type": "id", "prefix": "AP-", "width": 4},
            {"name": "iata_code", "type": "code", "pattern": "???"},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"},
            _cat("hub_tier", ["Major hub", "Secondary", "Regional"], weights=[2, 3, 5])]},
        {"name": "aircraft_type", "group": "Reference", "rows_weight": 0.0006, "columns": [
            {"name": "type_id", "type": "id", "prefix": "AT-", "width": 3},
            _cat("manufacturer", ["Airbus", "Boeing", "Embraer", "ATR"], weights=[4, 4, 1, 1]),
            {"name": "model", "type": "category", "depends_on": "manufacturer",
             "values_by": {"Airbus": ["A320", "A321", "A330", "A350"],
                           "Boeing": ["737", "787", "777", "747"],
                           "Embraer": ["E175", "E190"], "ATR": ["ATR72"]},
             "values": ["A320", "737", "787"]},
            {"name": "seats", "type": "int", "min": 70, "max": 400}]},
        {"name": "aircraft", "group": "Master data", "rows_weight": 0.01, "columns": [
            {"name": "aircraft_id", "type": "id", "prefix": "AC-", "width": 5},
            {"name": "tail_number", "type": "code", "pattern": "??-###??"},
            {"name": "type_id", "type": "fk", "ref": "aircraft_type"},
            {"name": "delivered_on", "type": "date", "start": "2005-01-01", "end": "2025-01-01"},
            {"name": "is_active", "type": "bool", "p_true": 0.92}]},
        {"name": "crew_member", "group": "Master data", "rows_weight": 0.02, "columns": [
            {"name": "crew_id", "type": "id", "prefix": "CR-", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email"},
            _cat("role", ["Captain", "First officer", "Cabin lead", "Cabin crew"], weights=[1, 1, 1, 6]),
            {"name": "hired_on", "type": "date", "start": "2000-01-01", "end": "2025-05-01"}]},
        {"name": "flight_schedule", "group": "Master data", "rows_weight": 0.05, "columns": [
            {"name": "schedule_id", "type": "id", "prefix": "SK-", "width": 6},
            {"name": "flight_number", "type": "code", "pattern": "??####"},
            {"name": "origin_id", "type": "fk", "ref": "airport"},
            {"name": "dest_id", "type": "fk", "ref": "airport"},
            {"name": "depart_local", "type": "text", "words": 1},
            _cat("days_of_week", ["Daily", "Weekdays", "Weekends", "MWF", "TuThSa"], weights=[4, 3, 1, 1, 1])]},
        {"name": "passenger", "group": "Master data", "rows_weight": 0.15, "columns": [
            {"name": "passenger_id", "type": "id", "prefix": "PAX-", "width": 7},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email", "null_rate": 0.05},
            {"name": "loyalty_tier", "type": "category",
             "values": ["None", "Silver", "Gold", "Platinum"], "weights": [8, 3, 2, 1]}]},
        {"name": "flight_leg", "group": "Transactions", "rows_weight": 0.4, "columns": [
            {"name": "leg_id", "type": "id", "prefix": "LEG-", "width": 8},
            {"name": "schedule_id", "type": "fk", "ref": "flight_schedule", "skew": True},
            {"name": "aircraft_id", "type": "fk", "ref": "aircraft"},
            {"name": "scheduled_depart", "type": "datetime", "start": "2023-01-01", "end": "2025-09-01"},
            {"name": "actual_depart", "type": "datetime", "after": "scheduled_depart", "offset_minutes": [0, 180]},
            _cat("status", ["On time", "Delayed", "Cancelled", "Diverted"], weights=[10, 3, 0.5, 0.2])]},
        {"name": "booking", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "booking_id", "type": "id", "prefix": "PNR-", "width": 8},
            {"name": "passenger_id", "type": "fk", "ref": "passenger", "skew": True},
            {"name": "leg_id", "type": "fk", "ref": "flight_leg", "skew": True},
            {"name": "booked_at", "type": "datetime", "start": "2022-06-01", "end": "2025-09-01"},
            _cat("cabin", ["Economy", "Premium economy", "Business", "First"], weights=[10, 2, 1.5, 0.3]),
            {"name": "fare_amount", "type": "decimal", "min": 40, "max": 4500, "skew": 2.5}]},
        {"name": "crew_assignment", "group": "Transactions", "rows_weight": 0.5, "columns": [
            {"name": "assignment_id", "type": "id", "prefix": "CA-", "width": 8},
            {"name": "leg_id", "type": "fk", "ref": "flight_leg"},
            {"name": "crew_id", "type": "fk", "ref": "crew_member"},
            _cat("duty", ["Operate", "Deadhead", "Reserve"], weights=[8, 1, 1])]},
        {"name": "baggage", "group": "Transactions", "rows_weight": 0.6, "columns": [
            {"name": "bag_id", "type": "id", "prefix": "BAG-", "width": 8},
            {"name": "booking_id", "type": "fk", "ref": "booking"},
            {"name": "weight_kg", "type": "decimal", "min": 2, "max": 32, "skew": 2},
            _cat("status", ["Checked", "Loaded", "Delivered", "Delayed"], weights=[2, 3, 6, 1])]},
        {"name": "turnaround_event", "group": "Transactions", "rows_weight": 0.25, "columns": [
            {"name": "event_id", "type": "id", "prefix": "TA-", "width": 8},
            {"name": "leg_id", "type": "fk", "ref": "flight_leg"},
            _cat("service", ["Fuel", "Catering", "Cleaning", "Maintenance", "Boarding"], weights=[2, 2, 2, 1, 3]),
            {"name": "started_at", "type": "datetime", "start": "2023-01-01", "end": "2025-09-01"},
            {"name": "duration_min", "type": "int", "min": 10, "max": 120}]},
        {"name": "delay_code", "group": "Reference", "rows_weight": 0.0005, "columns": [
            {"name": "delay_id", "type": "id", "prefix": "DLY-", "width": 3},
            _cat("code", ["WEATHER", "ATC", "TECH", "CREW", "PAX", "LATE_IN"], weights=[2, 2, 2, 1, 1, 2]),
            {"name": "description", "type": "text", "words": 5}]},
    ]


def _pack_banking() -> list[dict]:
    return [
        {"name": "branch", "group": "Reference", "rows_weight": 0.001, "columns": [
            {"name": "branch_id", "type": "id", "prefix": "BR-", "width": 4},
            {"name": "branch_name", "type": "text", "words": 2},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"}]},
        {"name": "product_type", "group": "Reference", "rows_weight": 0.0004, "columns": [
            {"name": "product_type_id", "type": "id", "prefix": "PT-", "width": 3},
            _cat("product_name", ["Current account", "Savings", "Credit card", "Mortgage", "Personal loan", "Investment"]),
            _cat("risk_class", ["Low", "Medium", "High"], weights=[4, 4, 2])]},
        {"name": "party", "group": "Master data", "rows_weight": 0.1, "columns": [
            {"name": "party_id", "type": "id", "prefix": "PTY-", "width": 7},
            {"name": "legal_name", "type": "company"},
            {"name": "contact_name", "type": "name"},
            {"name": "email", "type": "email", "null_rate": 0.04},
            {"name": "branch_id", "type": "fk", "ref": "branch"},
            _cat("party_type", ["Retail", "SME", "Corporate"], weights=[8, 2, 1]),
            {"name": "onboarded_on", "type": "date", "start": "2012-01-01", "end": "2025-06-01"}]},
        {"name": "account", "group": "Master data", "rows_weight": 0.15, "columns": [
            {"name": "account_id", "type": "id", "prefix": "ACC-", "width": 8},
            {"name": "party_id", "type": "fk", "ref": "party", "skew": True},
            {"name": "product_type_id", "type": "fk", "ref": "product_type"},
            {"name": "opened_on", "type": "date", "start": "2014-01-01", "end": "2025-08-01"},
            _cat("currency", ["USD", "EUR", "GBP", "INR", "SGD"], weights=[5, 3, 2, 2, 1]),
            {"name": "is_open", "type": "bool", "p_true": 0.9}]},
        {"name": "card", "group": "Master data", "rows_weight": 0.08, "columns": [
            {"name": "card_id", "type": "id", "prefix": "CRD-", "width": 8},
            {"name": "account_id", "type": "fk", "ref": "account"},
            _cat("network", ["Visa", "Mastercard", "Amex"], weights=[5, 4, 1]),
            {"name": "issued_on", "type": "date", "start": "2018-01-01", "end": "2025-08-01"},
            {"name": "is_blocked", "type": "bool", "p_true": 0.04}]},
        {"name": "ledger_entry", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "entry_id", "type": "id", "prefix": "LE-", "width": 10},
            {"name": "account_id", "type": "fk", "ref": "account", "skew": True},
            {"name": "posted_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"},
            {"name": "amount", "type": "decimal", "min": 1, "max": 25000, "skew": 3},
            _cat("direction", ["Credit", "Debit"], weights=[1, 1]),
            _cat("channel", ["Branch", "ATM", "Online", "Mobile", "Card"], weights=[1, 2, 3, 4, 5])]},
        {"name": "loan", "group": "Master data", "rows_weight": 0.04, "columns": [
            {"name": "loan_id", "type": "id", "prefix": "LN-", "width": 7},
            {"name": "party_id", "type": "fk", "ref": "party"},
            {"name": "principal", "type": "decimal", "min": 1000, "max": 800000, "skew": 2.5},
            {"name": "rate_pct", "type": "decimal", "min": 1, "max": 18, "decimals": 2},
            {"name": "started_on", "type": "date", "start": "2016-01-01", "end": "2025-06-01"},
            _cat("status", ["Current", "Arrears", "Closed", "Charged off"], weights=[10, 2, 3, 0.5])]},
        {"name": "loan_payment", "group": "Transactions", "rows_weight": 0.5, "columns": [
            {"name": "payment_id", "type": "id", "prefix": "LP-", "width": 9},
            {"name": "loan_id", "type": "fk", "ref": "loan"},
            {"name": "paid_at", "type": "datetime", "start": "2016-02-01", "end": "2025-09-01"},
            {"name": "amount", "type": "decimal", "min": 50, "max": 15000, "skew": 2.5}]},
        {"name": "fraud_alert", "group": "Transactions", "rows_weight": 0.05, "columns": [
            {"name": "alert_id", "type": "id", "prefix": "FA-", "width": 8},
            {"name": "entry_id", "type": "fk", "ref": "ledger_entry"},
            _cat("severity", ["Low", "Medium", "High"], weights=[5, 3, 1]),
            {"name": "raised_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"},
            {"name": "resolved", "type": "bool", "p_true": 0.7}]},
        {"name": "kyc_check", "group": "Transactions", "rows_weight": 0.08, "columns": [
            {"name": "check_id", "type": "id", "prefix": "KYC-", "width": 8},
            {"name": "party_id", "type": "fk", "ref": "party"},
            _cat("result", ["Pass", "Fail", "Review"], weights=[8, 1, 2]),
            {"name": "checked_on", "type": "date", "start": "2015-01-01", "end": "2025-08-01"}]},
        {"name": "advisor", "group": "Master data", "rows_weight": 0.005, "columns": [
            {"name": "advisor_id", "type": "id", "prefix": "ADV-", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "branch_id", "type": "fk", "ref": "branch"},
            _cat("desk", ["Retail", "Wealth", "Commercial"], weights=[5, 2, 2])]},
        {"name": "advice_session", "group": "Transactions", "rows_weight": 0.1, "columns": [
            {"name": "session_id", "type": "id", "prefix": "SES-", "width": 8},
            {"name": "advisor_id", "type": "fk", "ref": "advisor"},
            {"name": "party_id", "type": "fk", "ref": "party"},
            {"name": "held_at", "type": "datetime", "start": "2020-01-01", "end": "2025-09-01"},
            {"name": "duration_min", "type": "int", "min": 15, "max": 120}]},
    ]


def _pack_healthcare() -> list[dict]:
    return [
        {"name": "facility", "group": "Reference", "rows_weight": 0.001, "columns": [
            {"name": "facility_id", "type": "id", "prefix": "FAC-", "width": 4},
            {"name": "facility_name", "type": "company"},
            {"name": "city", "type": "city"},
            _cat("facility_type", ["Hospital", "Clinic", "Lab", "Imaging"], weights=[4, 4, 1, 1])]},
        {"name": "department", "group": "Reference", "rows_weight": 0.001, "columns": [
            {"name": "department_id", "type": "id", "prefix": "DEP-", "width": 3},
            _cat("department_name", ["Emergency", "Cardiology", "Orthopedics", "Pediatrics", "Oncology", "General"]),
            {"name": "facility_id", "type": "fk", "ref": "facility"}]},
        {"name": "clinician", "group": "Master data", "rows_weight": 0.02, "columns": [
            {"name": "clinician_id", "type": "id", "prefix": "CLN-", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "department_id", "type": "fk", "ref": "department"},
            _cat("role", ["Physician", "Nurse", "Technician", "Resident"], weights=[3, 5, 2, 2])]},
        {"name": "patient", "group": "Master data", "rows_weight": 0.12, "columns": [
            {"name": "patient_id", "type": "id", "prefix": "PAT-", "width": 7},
            {"name": "full_name", "type": "name"},
            {"name": "year_of_birth", "type": "int", "min": 1930, "max": 2020},
            _cat("sex", ["F", "M", "Other"], weights=[10, 10, 1]),
            {"name": "registered_on", "type": "date", "start": "2010-01-01", "end": "2025-08-01"}]},
        {"name": "encounter", "group": "Transactions", "rows_weight": 0.5, "columns": [
            {"name": "encounter_id", "type": "id", "prefix": "ENC-", "width": 8},
            {"name": "patient_id", "type": "fk", "ref": "patient", "skew": True},
            {"name": "facility_id", "type": "fk", "ref": "facility"},
            {"name": "clinician_id", "type": "fk", "ref": "clinician"},
            {"name": "admitted_at", "type": "datetime", "start": "2021-01-01", "end": "2025-09-01"},
            _cat("encounter_class", ["Inpatient", "Outpatient", "Emergency", "Telehealth"], weights=[2, 6, 2, 1])]},
        {"name": "diagnosis", "group": "Transactions", "rows_weight": 0.7, "columns": [
            {"name": "diagnosis_id", "type": "id", "prefix": "DX-", "width": 8},
            {"name": "encounter_id", "type": "fk", "ref": "encounter"},
            {"name": "icd_code", "type": "code", "pattern": "?##.?"},
            _cat("priority", ["Primary", "Secondary"], weights=[1, 2])]},
        {"name": "procedure_event", "group": "Transactions", "rows_weight": 0.4, "columns": [
            {"name": "procedure_id", "type": "id", "prefix": "PR-", "width": 8},
            {"name": "encounter_id", "type": "fk", "ref": "encounter"},
            {"name": "cpt_code", "type": "code", "pattern": "#####"},
            {"name": "performed_at", "type": "datetime", "start": "2021-01-01", "end": "2025-09-01"}]},
        {"name": "medication_order", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "order_id", "type": "id", "prefix": "RX-", "width": 9},
            {"name": "encounter_id", "type": "fk", "ref": "encounter"},
            {"name": "drug_name", "type": "text", "words": 2},
            {"name": "dose_mg", "type": "decimal", "min": 1, "max": 1000, "skew": 2},
            {"name": "ordered_at", "type": "datetime", "start": "2021-01-01", "end": "2025-09-01"}]},
        {"name": "lab_order", "group": "Transactions", "rows_weight": 0.6, "columns": [
            {"name": "lab_id", "type": "id", "prefix": "LB-", "width": 8},
            {"name": "encounter_id", "type": "fk", "ref": "encounter"},
            _cat("panel", ["CBC", "Metabolic", "Lipid", "Coagulation", "Culture"], weights=[3, 3, 2, 1, 1]),
            {"name": "ordered_at", "type": "datetime", "start": "2021-01-01", "end": "2025-09-01"}]},
        {"name": "claim", "group": "Transactions", "rows_weight": 0.35, "columns": [
            {"name": "claim_id", "type": "id", "prefix": "CLM-", "width": 8},
            {"name": "encounter_id", "type": "fk", "ref": "encounter"},
            {"name": "billed_amount", "type": "decimal", "min": 50, "max": 80000, "skew": 3},
            {"name": "paid_amount", "type": "decimal", "min": 0, "max": 80000, "skew": 3},
            _cat("status", ["Submitted", "Paid", "Denied", "Appealed"], weights=[3, 6, 1, 1])]},
        {"name": "allergy", "group": "Master data", "rows_weight": 0.05, "columns": [
            {"name": "allergy_id", "type": "id", "prefix": "ALG-", "width": 7},
            {"name": "patient_id", "type": "fk", "ref": "patient"},
            _cat("substance", ["Penicillin", "Peanut", "Latex", "Iodine", "Aspirin"], weights=[3, 2, 1, 1, 2]),
            _cat("severity", ["Mild", "Moderate", "Severe"], weights=[4, 3, 1])]},
        {"name": "appointment", "group": "Transactions", "rows_weight": 0.3, "columns": [
            {"name": "appointment_id", "type": "id", "prefix": "APT-", "width": 8},
            {"name": "patient_id", "type": "fk", "ref": "patient"},
            {"name": "clinician_id", "type": "fk", "ref": "clinician"},
            {"name": "scheduled_at", "type": "datetime", "start": "2022-01-01", "end": "2025-12-01"},
            _cat("status", ["Booked", "Completed", "No-show", "Cancelled"], weights=[3, 6, 1, 1])]},
    ]


def _pack_logistics() -> list[dict]:
    return [
        {"name": "warehouse", "group": "Reference", "rows_weight": 0.001, "columns": [
            {"name": "warehouse_id", "type": "id", "prefix": "WH-", "width": 4},
            {"name": "warehouse_name", "type": "text", "words": 2},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"}]},
        {"name": "carrier", "group": "Reference", "rows_weight": 0.0005, "columns": [
            {"name": "carrier_id", "type": "id", "prefix": "CAR-", "width": 3},
            {"name": "carrier_name", "type": "company"},
            _cat("mode", ["Road", "Air", "Sea", "Rail"], weights=[5, 2, 2, 1])]},
        {"name": "sku", "group": "Master data", "rows_weight": 0.05, "columns": [
            {"name": "sku_id", "type": "id", "prefix": "SKU-", "width": 6},
            {"name": "sku_code", "type": "code", "pattern": "??-#####"},
            {"name": "description", "type": "text", "words": 4},
            {"name": "unit_weight_kg", "type": "decimal", "min": 0.1, "max": 200, "skew": 2.5}]},
        {"name": "consignor", "group": "Master data", "rows_weight": 0.04, "columns": [
            {"name": "consignor_id", "type": "id", "prefix": "CSG-", "width": 6},
            {"name": "company_name", "type": "company"},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"}]},
        {"name": "shipment", "group": "Transactions", "rows_weight": 0.4, "columns": [
            {"name": "shipment_id", "type": "id", "prefix": "SHP-", "width": 8},
            {"name": "consignor_id", "type": "fk", "ref": "consignor", "skew": True},
            {"name": "origin_wh_id", "type": "fk", "ref": "warehouse"},
            {"name": "dest_wh_id", "type": "fk", "ref": "warehouse"},
            {"name": "carrier_id", "type": "fk", "ref": "carrier"},
            {"name": "shipped_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"},
            _cat("status", ["In transit", "Delivered", "Exception", "Customs"], weights=[3, 6, 1, 1])]},
        {"name": "shipment_line", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "line_id", "type": "id", "prefix": "SL-", "width": 9},
            {"name": "shipment_id", "type": "fk", "ref": "shipment"},
            {"name": "sku_id", "type": "fk", "ref": "sku", "skew": True},
            {"name": "quantity", "type": "int", "min": 1, "max": 500},
            {"name": "line_weight_kg", "type": "derived", "expr": "quantity * 1", "decimals": 1}]},
        {"name": "inventory_balance", "group": "Transactions", "rows_weight": 0.3, "columns": [
            {"name": "balance_id", "type": "id", "prefix": "INV-", "width": 8},
            {"name": "warehouse_id", "type": "fk", "ref": "warehouse"},
            {"name": "sku_id", "type": "fk", "ref": "sku"},
            {"name": "on_hand", "type": "int", "min": 0, "max": 20000},
            {"name": "as_of", "type": "date", "start": "2023-01-01", "end": "2025-09-01"}]},
        {"name": "route", "group": "Master data", "rows_weight": 0.01, "columns": [
            {"name": "route_id", "type": "id", "prefix": "RT-", "width": 5},
            {"name": "origin_wh_id", "type": "fk", "ref": "warehouse"},
            {"name": "dest_wh_id", "type": "fk", "ref": "warehouse"},
            {"name": "transit_hours", "type": "int", "min": 4, "max": 240}]},
        {"name": "vehicle", "group": "Master data", "rows_weight": 0.008, "columns": [
            {"name": "vehicle_id", "type": "id", "prefix": "VEH-", "width": 5},
            {"name": "carrier_id", "type": "fk", "ref": "carrier"},
            {"name": "plate", "type": "code", "pattern": "??-####-?"},
            {"name": "capacity_kg", "type": "int", "min": 500, "max": 25000}]},
        {"name": "stop_event", "group": "Transactions", "rows_weight": 0.6, "columns": [
            {"name": "stop_id", "type": "id", "prefix": "STP-", "width": 8},
            {"name": "shipment_id", "type": "fk", "ref": "shipment"},
            {"name": "warehouse_id", "type": "fk", "ref": "warehouse"},
            {"name": "arrived_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"},
            _cat("stop_type", ["Pickup", "Drop", "Hub"], weights=[3, 3, 2])]},
        {"name": "damage_report", "group": "Transactions", "rows_weight": 0.04, "columns": [
            {"name": "report_id", "type": "id", "prefix": "DMG-", "width": 7},
            {"name": "shipment_id", "type": "fk", "ref": "shipment"},
            _cat("severity", ["Minor", "Major", "Total loss"], weights=[6, 3, 1]),
            {"name": "reported_on", "type": "date", "start": "2022-01-01", "end": "2025-09-01"}]},
        {"name": "driver", "group": "Master data", "rows_weight": 0.01, "columns": [
            {"name": "driver_id", "type": "id", "prefix": "DRV-", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "carrier_id", "type": "fk", "ref": "carrier"},
            {"name": "license_expires", "type": "date", "start": "2024-01-01", "end": "2030-12-31"}]},
    ]


def _pack_telecom() -> list[dict]:
    return [
        {"name": "plan", "group": "Reference", "rows_weight": 0.0005, "columns": [
            {"name": "plan_id", "type": "id", "prefix": "PLN-", "width": 3},
            {"name": "plan_name", "type": "text", "words": 2},
            {"name": "monthly_fee", "type": "decimal", "min": 5, "max": 120, "skew": 2},
            {"name": "data_gb", "type": "int", "min": 1, "max": 500}]},
        {"name": "cell_tower", "group": "Reference", "rows_weight": 0.005, "columns": [
            {"name": "tower_id", "type": "id", "prefix": "TWR-", "width": 5},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"},
            _cat("tech", ["4G", "5G", "LTE"], weights=[4, 3, 3])]},
        {"name": "subscriber", "group": "Master data", "rows_weight": 0.12, "columns": [
            {"name": "subscriber_id", "type": "id", "prefix": "SUB-", "width": 7},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email", "null_rate": 0.05},
            {"name": "msisdn", "type": "code", "pattern": "+###########"},
            {"name": "plan_id", "type": "fk", "ref": "plan"},
            {"name": "activated_on", "type": "date", "start": "2015-01-01", "end": "2025-08-01"},
            {"name": "is_active", "type": "bool", "p_true": 0.88}]},
        {"name": "device", "group": "Master data", "rows_weight": 0.1, "columns": [
            {"name": "device_id", "type": "id", "prefix": "DEV-", "width": 7},
            {"name": "subscriber_id", "type": "fk", "ref": "subscriber"},
            {"name": "imei", "type": "code", "pattern": "###############"},
            _cat("os", ["Android", "iOS", "Other"], weights=[6, 3, 1]),
            {"name": "registered_on", "type": "date", "start": "2016-01-01", "end": "2025-08-01"}]},
        {"name": "usage_record", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "usage_id", "type": "id", "prefix": "USG-", "width": 10},
            {"name": "subscriber_id", "type": "fk", "ref": "subscriber", "skew": True},
            {"name": "tower_id", "type": "fk", "ref": "cell_tower"},
            {"name": "started_at", "type": "datetime", "start": "2023-01-01", "end": "2025-09-01"},
            {"name": "data_mb", "type": "decimal", "min": 0.1, "max": 5000, "skew": 3},
            _cat("usage_type", ["Data", "Voice", "SMS"], weights=[8, 2, 1])]},
        {"name": "invoice", "group": "Transactions", "rows_weight": 0.35, "columns": [
            {"name": "invoice_id", "type": "id", "prefix": "INV-", "width": 8},
            {"name": "subscriber_id", "type": "fk", "ref": "subscriber"},
            {"name": "period_start", "type": "date", "start": "2022-01-01", "end": "2025-08-01"},
            {"name": "amount_due", "type": "decimal", "min": 5, "max": 400, "skew": 2},
            _cat("status", ["Paid", "Open", "Overdue"], weights=[8, 2, 1])]},
        {"name": "payment", "group": "Transactions", "rows_weight": 0.3, "columns": [
            {"name": "payment_id", "type": "id", "prefix": "PAY-", "width": 8},
            {"name": "invoice_id", "type": "fk", "ref": "invoice"},
            {"name": "paid_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"},
            {"name": "amount", "type": "decimal", "min": 5, "max": 400, "skew": 2}]},
        {"name": "support_ticket", "group": "Transactions", "rows_weight": 0.08, "columns": [
            {"name": "ticket_id", "type": "id", "prefix": "TKT-", "width": 8},
            {"name": "subscriber_id", "type": "fk", "ref": "subscriber"},
            _cat("topic", ["Billing", "Network", "Device", "Plan change"], weights=[3, 4, 2, 2]),
            {"name": "opened_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"},
            _cat("status", ["Open", "Resolved", "Escalated"], weights=[2, 6, 1])]},
        {"name": "roaming_partner", "group": "Reference", "rows_weight": 0.0008, "columns": [
            {"name": "partner_id", "type": "id", "prefix": "ROM-", "width": 3},
            {"name": "partner_name", "type": "company"},
            {"name": "country", "type": "country"}]},
        {"name": "roaming_session", "group": "Transactions", "rows_weight": 0.15, "columns": [
            {"name": "session_id", "type": "id", "prefix": "RS-", "width": 8},
            {"name": "subscriber_id", "type": "fk", "ref": "subscriber"},
            {"name": "partner_id", "type": "fk", "ref": "roaming_partner"},
            {"name": "started_at", "type": "datetime", "start": "2023-01-01", "end": "2025-09-01"},
            {"name": "data_mb", "type": "decimal", "min": 1, "max": 2000, "skew": 2.5}]},
        {"name": "promo", "group": "Reference", "rows_weight": 0.0006, "columns": [
            {"name": "promo_id", "type": "id", "prefix": "PRM-", "width": 3},
            {"name": "promo_name", "type": "text", "words": 3},
            {"name": "discount_pct", "type": "decimal", "min": 5, "max": 50, "decimals": 0}]},
        {"name": "promo_redemption", "group": "Transactions", "rows_weight": 0.1, "columns": [
            {"name": "redemption_id", "type": "id", "prefix": "RED-", "width": 8},
            {"name": "promo_id", "type": "fk", "ref": "promo"},
            {"name": "subscriber_id", "type": "fk", "ref": "subscriber"},
            {"name": "redeemed_at", "type": "datetime", "start": "2022-01-01", "end": "2025-09-01"}]},
    ]


def _pack_education() -> list[dict]:
    return [
        {"name": "campus", "group": "Reference", "rows_weight": 0.0004, "columns": [
            {"name": "campus_id", "type": "id", "prefix": "CAM-", "width": 3},
            {"name": "campus_name", "type": "text", "words": 2},
            {"name": "city", "type": "city"},
            {"name": "country", "type": "country"}]},
        {"name": "department", "group": "Reference", "rows_weight": 0.001, "columns": [
            {"name": "department_id", "type": "id", "prefix": "DEP-", "width": 3},
            _cat("department_name", ["Computer Science", "Biology", "Economics", "History", "Engineering", "Arts"]),
            {"name": "campus_id", "type": "fk", "ref": "campus"}]},
        {"name": "instructor", "group": "Master data", "rows_weight": 0.015, "columns": [
            {"name": "instructor_id", "type": "id", "prefix": "INS-", "width": 5},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email"},
            {"name": "department_id", "type": "fk", "ref": "department"},
            {"name": "hired_on", "type": "date", "start": "2005-01-01", "end": "2025-05-01"}]},
        {"name": "student", "group": "Master data", "rows_weight": 0.12, "columns": [
            {"name": "student_id", "type": "id", "prefix": "STU-", "width": 7},
            {"name": "full_name", "type": "name"},
            {"name": "email", "type": "email"},
            {"name": "campus_id", "type": "fk", "ref": "campus"},
            {"name": "enrolled_on", "type": "date", "start": "2016-01-01", "end": "2025-08-01"},
            _cat("status", ["Active", "Leave", "Graduated", "Withdrawn"], weights=[8, 1, 3, 1])]},
        {"name": "course", "group": "Master data", "rows_weight": 0.04, "columns": [
            {"name": "course_id", "type": "id", "prefix": "CRS-", "width": 5},
            {"name": "course_code", "type": "code", "pattern": "???-###"},
            {"name": "title", "type": "text", "words": 4},
            {"name": "department_id", "type": "fk", "ref": "department"},
            {"name": "credits", "type": "int", "min": 1, "max": 6}]},
        {"name": "section", "group": "Master data", "rows_weight": 0.08, "columns": [
            {"name": "section_id", "type": "id", "prefix": "SEC-", "width": 6},
            {"name": "course_id", "type": "fk", "ref": "course"},
            {"name": "instructor_id", "type": "fk", "ref": "instructor"},
            _cat("term", ["Fall", "Spring", "Summer"], weights=[4, 4, 2]),
            {"name": "year", "type": "int", "min": 2019, "max": 2025}]},
        {"name": "enrollment", "group": "Transactions", "rows_weight": 1.0, "columns": [
            {"name": "enrollment_id", "type": "id", "prefix": "ENR-", "width": 9},
            {"name": "section_id", "type": "fk", "ref": "section", "skew": True},
            {"name": "student_id", "type": "fk", "ref": "student", "skew": True},
            {"name": "enrolled_at", "type": "datetime", "start": "2019-01-01", "end": "2025-08-01"},
            _cat("grade", ["A", "B", "C", "D", "F", "W"], weights=[4, 4, 3, 1, 0.5, 1])]},
        {"name": "assignment", "group": "Transactions", "rows_weight": 0.5, "columns": [
            {"name": "assignment_id", "type": "id", "prefix": "ASG-", "width": 8},
            {"name": "section_id", "type": "fk", "ref": "section"},
            {"name": "title", "type": "text", "words": 3},
            {"name": "due_on", "type": "date", "start": "2019-02-01", "end": "2025-12-01"},
            {"name": "max_score", "type": "int", "min": 10, "max": 100}]},
        {"name": "submission", "group": "Transactions", "rows_weight": 0.8, "columns": [
            {"name": "submission_id", "type": "id", "prefix": "SUB-", "width": 9},
            {"name": "assignment_id", "type": "fk", "ref": "assignment"},
            {"name": "student_id", "type": "fk", "ref": "student"},
            {"name": "submitted_at", "type": "datetime", "start": "2019-02-01", "end": "2025-12-01"},
            {"name": "score", "type": "decimal", "min": 0, "max": 100, "decimals": 1}]},
        {"name": "tuition_invoice", "group": "Transactions", "rows_weight": 0.2, "columns": [
            {"name": "invoice_id", "type": "id", "prefix": "TIN-", "width": 8},
            {"name": "student_id", "type": "fk", "ref": "student"},
            {"name": "amount", "type": "decimal", "min": 500, "max": 40000, "skew": 2},
            {"name": "due_on", "type": "date", "start": "2019-01-01", "end": "2025-12-01"},
            _cat("status", ["Paid", "Open", "Overdue"], weights=[7, 2, 1])]},
        {"name": "scholarship", "group": "Reference", "rows_weight": 0.0008, "columns": [
            {"name": "scholarship_id", "type": "id", "prefix": "SCH-", "width": 4},
            {"name": "name", "type": "text", "words": 3},
            {"name": "amount", "type": "decimal", "min": 500, "max": 25000, "skew": 2}]},
        {"name": "scholarship_award", "group": "Transactions", "rows_weight": 0.06, "columns": [
            {"name": "award_id", "type": "id", "prefix": "AWD-", "width": 7},
            {"name": "scholarship_id", "type": "fk", "ref": "scholarship"},
            {"name": "student_id", "type": "fk", "ref": "student"},
            {"name": "awarded_on", "type": "date", "start": "2018-01-01", "end": "2025-08-01"}]},
    ]


_DOMAIN_PACKS = {
    "retail": _pack_retail,
    "pharma": _pack_pharma,
    "airline": _pack_airline,
    "banking": _pack_banking,
    "healthcare": _pack_healthcare,
    "logistics": _pack_logistics,
    "telecom": _pack_telecom,
    "education": _pack_education,
}


def builtin_blueprint(domain: str, tables: int = 12) -> dict:
    """Industry-specific offline design when AI is unavailable.

    Table names follow the domain (pharma → trial/patient, airline → flight_leg,
    …) instead of always emitting retail customer/product tables.
    """
    d = domain.strip()[:80] or "business"
    pack_key = _domain_pack(d)
    all_tables = list(_DOMAIN_PACKS[pack_key]())
    keep = all_tables[:max(4, min(int(tables), len(all_tables)))]
    return normalise_blueprint({
        "domain": d,
        "tables": keep,
        "description": (
            f"Built-in {pack_key} data model for {d} "
            f"({len(keep)} tables; use AI for a fully custom design)."
        ),
    })


# ================================================================ the data
FIRST = ["Olivia", "Liam", "Emma", "Noah", "Ava", "Oliver", "Sophia", "Elijah", "Isabella", "James",
         "Mia", "Lucas", "Amelia", "Mason", "Harper", "Ethan", "Evelyn", "Logan", "Abigail", "Aiden",
         "Priya", "Arjun", "Wei", "Mei", "Hiro", "Yuki", "Fatima", "Omar", "Sofia", "Mateo",
         "Chloe", "Henry", "Grace", "Jack", "Zoe", "Leo", "Nora", "Ravi", "Anika", "Daniel"]
LAST = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Martinez",
        "Wilson", "Anderson", "Taylor", "Thomas", "Moore", "Jackson", "Martin", "Lee", "Thompson",
        "White", "Harris", "Patel", "Sharma", "Chen", "Wang", "Kim", "Nguyen", "Khan", "Ali",
        "Silva", "Rossi", "Muller", "Dubois", "Novak", "Kowalski", "Tanaka", "Sato", "Singh", "Reyes"]
CITY = ["London", "Paris", "Berlin", "Madrid", "Rome", "Amsterdam", "Dublin", "Lisbon", "Vienna",
        "New York", "Chicago", "Houston", "Phoenix", "Seattle", "Boston", "Denver", "Toronto",
        "Mumbai", "Delhi", "Bengaluru", "Singapore", "Tokyo", "Seoul", "Sydney", "Dubai",
        "Sao Paulo", "Mexico City", "Cape Town", "Nairobi", "Warsaw"]
COUNTRY = ["United States", "United Kingdom", "Germany", "France", "Spain", "Italy", "Netherlands",
           "India", "China", "Japan", "Singapore", "Australia", "Canada", "Brazil", "Mexico",
           "South Africa", "UAE", "Ireland", "Poland", "Sweden"]
COMPANY_A = ["Apex", "Blue", "Crest", "Delta", "Evergreen", "Falcon", "Global", "Harbor", "Iron",
             "Jade", "Keystone", "Lumen", "Meridian", "Nova", "Orbit", "Pioneer", "Quantum",
             "Summit", "Titan", "Union", "Vertex", "Westgate", "Zenith"]
COMPANY_B = ["Industries", "Holdings", "Partners", "Systems", "Group", "Solutions", "Logistics",
             "Trading", "Labs", "Works", "Foods", "Energy", "Health", "Retail", "Capital"]
STREET = ["Oak", "Maple", "Cedar", "Pine", "Elm", "Lake", "Hill", "Park", "River", "Sunset",
          "Main", "High", "Church", "Mill", "Station", "King", "Queen", "Garden", "Bridge", "Market"]
STREET_TYPE = ["Street", "Avenue", "Road", "Lane", "Drive", "Way", "Court", "Place"]
WORDS = ["steady", "quick", "review", "update", "standard", "request", "follow", "customer", "delivery",
         "approved", "pending", "revised", "priority", "regular", "special", "batch", "account",
         "service", "contact", "issue", "resolved", "scheduled", "checked", "notes", "ready",
         "pickup", "invoice", "order", "plan", "stock", "supplier", "quality", "report", "team"]
MAIL = ["example.com", "mail.example.org", "corp.example.net", "demo.example.com"]
PRIME = 4294967291                       # the largest prime below 2**32


class _Maker:
    """Turns a design into one SELECT per table, over range(1, rows + 1)."""

    def __init__(self, bp: dict, plan: dict, seed: int):
        self.bp, self.plan, self.seed = bp, plan, int(seed)
        self.tables = {t["name"]: t for t in bp["tables"]}

    # -- randomness: a repeatable uniform number in [0, 1) per row, column and use
    def _salt(self, table: str, column: str, use: int = 0) -> int:
        h = hashlib.sha1(f"{self.seed}|{table}|{column}|{use}".encode()).hexdigest()
        return int(h[:10], 16)

    def u(self, table: str, column: str, use: int = 0) -> str:
        return f"((hash(i + {self._salt(table, column, use)}) % {PRIME}) / {PRIME}.0)"

    @staticmethod
    def pick(values: list, u: str) -> str:
        items = ", ".join(_q(v) for v in values)
        return f"list_extract([{items}], 1 + CAST(floor({u} * {len(values)}) AS INTEGER))"

    @staticmethod
    def _category(values: list, weights, u: str) -> str:
        values = [str(v) for v in values]
        weights = weights or [1.0 / (k + 1) ** 0.7 for k in range(len(values))]
        total = sum(_num(w, 1) for w in weights)
        acc, parts = 0.0, []
        for v, w in zip(values[:-1], weights[:-1]):
            acc += _num(w, 1) / total
            parts.append(f"WHEN {u} < {acc!r} THEN {_q(v)}")
        return f"CASE {' '.join(parts)} ELSE {_q(values[-1])} END" if parts else _q(values[0])

    # -- ids
    def id_expr(self, table: str, idx: str) -> str:
        col = next(c for c in self.tables[table]["columns"] if c["type"] == "id")
        prefix = str(col.get("prefix") or "")
        width = int(_num(col.get("width", 0), 0))
        rows = self.plan[table]
        if prefix or width:
            width = max(width, len(str(rows)))
            return f"{_q(prefix)} || lpad(CAST({idx} AS VARCHAR), {width}, '0')"
        return idx

    # -- one column
    def expr(self, table: str, c: dict) -> str:
        t, name, kind = table, c["name"], c["type"]
        u = lambda use=0: self.u(t, name, use)  # noqa: E731
        if kind == "id":
            return self.id_expr(t, "i")
        if kind == "fk":
            parent = c["ref"]
            n = self.plan[parent]
            r = f"pow({u()}, 2.2)" if c.get("skew") in (True, 1, "true") else u()
            return self.id_expr(parent, f"(1 + CAST(floor({r} * {n}) AS BIGINT))")
        if kind == "int":
            lo, hi = int(_num(c.get("min", 0), 0)), int(_num(c.get("max", 1000), 1000))
            return f"CAST({lo} + floor({u()} * {hi - lo + 1}) AS BIGINT)"
        if kind == "decimal":
            lo, hi = _num(c.get("min", 0), 0.0), _num(c.get("max", 1000), 1000.0)
            dec, skew = int(_num(c.get("decimals", 2), 2)), _num(c.get("skew", 1), 1.0)
            return f"CAST(round({lo!r} + ({hi!r} - {lo!r}) * pow({u()}, {skew!r}), {dec}) AS DOUBLE)"
        if kind == "category":
            if c.get("depends_on") and c.get("values_by"):
                parent = next(col for col in self.tables[t]["columns"] if col["name"] == c["depends_on"])
                parent_sql = self.expr(t, parent)
                branches = [f"WHEN ({parent_sql}) = {_q(key)} THEN {self._category(vals, None, u(10 + n))}"
                            for n, (key, vals) in enumerate(c["values_by"].items())]
                return (f"CASE {' '.join(branches)} ELSE "
                        f"{self._category(c['values'], c.get('weights'), u())} END")
            return self._category(c["values"], c.get("weights"), u())
        if kind == "name":
            return f"{self.pick(FIRST, u(1))} || ' ' || {self.pick(LAST, u(2))}"
        if kind == "first_name":
            return self.pick(FIRST, u())
        if kind == "last_name":
            return self.pick(LAST, u())
        if kind == "email":
            return (f"lower({self.pick(FIRST, u(1))}) || '.' || lower({self.pick(LAST, u(2))}) || "
                    f"CAST(i % 997 AS VARCHAR) || '@' || {self.pick(MAIL, u(3))}")
        if kind == "phone":
            return (f"'+1-' || CAST(200 + CAST(floor({u(1)} * 799) AS INTEGER) AS VARCHAR) || '-' || "
                    f"CAST(200 + CAST(floor({u(2)} * 799) AS INTEGER) AS VARCHAR) || '-' || "
                    f"lpad(CAST(CAST(floor({u(3)} * 10000) AS INTEGER) AS VARCHAR), 4, '0')")
        if kind == "city":
            return self.pick(CITY, u())
        if kind == "country":
            return self.pick(COUNTRY, u())
        if kind == "company":
            return f"{self.pick(COMPANY_A, u(1))} || ' ' || {self.pick(COMPANY_B, u(2))}"
        if kind == "address":
            return (f"CAST(1 + CAST(floor({u(1)} * 9899) AS INTEGER) AS VARCHAR) || ' ' || "
                    f"{self.pick(STREET, u(2))} || ' ' || {self.pick(STREET_TYPE, u(3))}")
        if kind == "text":
            if c.get("values"):
                return self.pick([str(v) for v in c["values"]], u())
            n = max(1, min(30, int(_num(c.get("words", 6), 6))))
            return " || ' ' || ".join(self.pick(WORDS, u(k)) for k in range(n))
        if kind in ("date", "datetime") and c.get("after"):
            ref = next(col for col in self.tables[t]["columns"] if col["name"] == c["after"])
            base = self.expr(t, ref)
            if kind == "date":
                lo, hi = (int(_num(x, 0)) for x in c.get("offset_days") or (0, 30))
                return f"CAST(({base}) + CAST({lo} + floor({u()} * {hi - lo + 1}) AS INTEGER) AS DATE)"
            lo, hi = (int(_num(x, 0)) for x in c.get("offset_minutes") or (0, 1440))
            return (f"CAST(({base}) + CAST({lo * 60} + floor({u()} * {(hi - lo) * 60 + 1}) AS BIGINT) "
                    f"* INTERVAL 1 SECOND AS TIMESTAMP)")
        if kind in ("date", "datetime"):
            start = _date(c.get("start", "2019-01-01"), dt.date(2019, 1, 1))
            end = _date(c.get("end", "2025-12-31"), dt.date(2025, 12, 31))
            if kind == "date":
                days = (end - start).days
                return f"CAST(DATE {_q(start.isoformat())} + CAST(floor({u()} * {days + 1}) AS INTEGER) AS DATE)"
            secs = (end - start).days * 86400 + 86399
            return (f"CAST(TIMESTAMP {_q(start.isoformat() + ' 00:00:00')} + "
                    f"CAST(floor({u()} * {secs + 1}) AS BIGINT) * INTERVAL 1 SECOND AS TIMESTAMP)")
        if kind == "bool":
            return f"({u()} < {_num(c.get('p_true', 0.5), 0.5)!r})"
        if kind == "code":
            out = []
            for k, ch in enumerate(str(c.get("pattern", "??-####"))):
                if ch == "#":
                    out.append(f"CAST(CAST(floor({u(k)} * 10) AS INTEGER) AS VARCHAR)")
                elif ch == "?":
                    out.append(f"chr(65 + CAST(floor({u(k)} * 26) AS INTEGER))")
                else:
                    out.append(_q(ch))
            return " || ".join(out)
        raise DesignError(f"cannot generate a {kind} column")

    def select(self, table: str) -> str:
        """The SELECT that produces the table (columns in design order)."""
        t = self.tables[table]
        base, derived = [], {}
        for c in t["columns"]:
            if c["type"] == "derived":
                continue
            e = self.expr(table, c)
            rate = _num(c.get("null_rate", 0), 0.0)
            if rate and c["type"] != "id":
                e = f"CASE WHEN {self.u(table, c['name'], 99)} < {rate!r} THEN NULL ELSE {e} END"
            base.append(f'{e} AS "{c["name"]}"')
        final = []
        for c in t["columns"]:
            if c["type"] == "derived":
                expr = re.sub(r"[A-Za-z_][A-Za-z0-9_]*",
                              lambda m: f"({derived[m.group(0)]})" if m.group(0) in derived else f'"{m.group(0)}"',
                              str(c["expr"]))
                dec = int(_num(c.get("decimals", 2), 2))
                derived[c["name"]] = expr
                final.append(f'CASE WHEN isfinite(CAST({expr} AS DOUBLE)) THEN '
                             f'CAST(round(CAST({expr} AS DOUBLE), {dec}) AS DOUBLE) END AS "{c["name"]}"')
            else:
                final.append(f'"{c["name"]}"')
        return (f"SELECT {', '.join(final)} FROM (SELECT {', '.join(base)} "
                f"FROM range(1, {self.plan[table] + 1}) AS t(i))")


def _sqlite_type(duck_type: str) -> str:
    t = duck_type.upper()
    if t in ("BIGINT", "INTEGER", "SMALLINT", "TINYINT", "HUGEINT", "BOOLEAN"):
        return "INTEGER"
    if t.startswith(("DOUBLE", "FLOAT", "DECIMAL", "REAL")):
        return "REAL"
    return "TEXT"


def _to_sqlite(con, select: str, db: sqlite3.Connection, table: str, pk: str) -> int:
    cur = con.execute(f"DESCRIBE {select}")
    cols = [(r[0], _sqlite_type(str(r[1]))) for r in cur.fetchall()]
    ddl = ", ".join(f'"{n}" {t}' + (" PRIMARY KEY" if n == pk else "") for n, t in cols)
    db.execute(f'CREATE TABLE "{table}" ({ddl})')
    marks = ", ".join("?" for _ in cols)
    res = con.execute(select)
    total = 0
    while True:
        rows = res.fetchmany(100_000)
        if not rows:
            break
        db.executemany(
            f'INSERT INTO "{table}" VALUES ({marks})',
            [tuple(v.isoformat(sep=" ") if isinstance(v, dt.datetime) else
                   v.isoformat() if isinstance(v, dt.date) else
                   int(v) if isinstance(v, bool) else v for v in row) for row in rows])
        total += len(rows)
    return total


def generate(bp: dict, out_dir, fmt: str, largest: int, seed: int = 42, progress=print) -> dict:
    """Write the data. Returns what was made (folder, rows and bytes per table)."""
    bp = normalise_blueprint(bp)
    problems = validate_blueprint(bp)
    if problems:
        raise DesignError("; ".join(problems[:6]))
    if fmt not in {f[0] for f in FORMATS}:
        raise ValueError(f"format must be one of {', '.join(f[0] for f in FORMATS)}")
    plan = plan_sizes(bp, largest)
    root = Path(out_dir) / slug(bp["domain"])
    root.mkdir(parents=True, exist_ok=True)
    maker = _Maker(bp, plan, seed)
    con = duckdb.connect()
    con.execute(f"SET temp_directory = {_q((root / '.tmp').as_posix())}")
    report = {"folder": str(root), "format": fmt, "seed": seed, "tables": {}}
    started = time.time()
    store = sqlite_db = None
    if fmt == "duckdb":
        db_path = root / f"{slug(bp['domain'])}.duckdb"
        db_path.unlink(missing_ok=True)
        store = duckdb.connect(str(db_path))
    elif fmt == "sqlite":
        db_path = root / f"{slug(bp['domain'])}.sqlite"
        db_path.unlink(missing_ok=True)
        sqlite_db = sqlite3.connect(db_path)
    try:
        for t in ordered_tables(bp):
            name, rows, began = t["name"], plan[t["name"]], time.time()
            select = maker.select(name)
            if fmt in ("csv", "parquet"):
                folder = root / t["group"]
                folder.mkdir(exist_ok=True)
                path = folder / f"{name}.{fmt}"
                opts = "FORMAT CSV, HEADER" if fmt == "csv" else "FORMAT PARQUET, COMPRESSION ZSTD"
                con.execute(f"COPY ({select}) TO {_q(path.as_posix())} ({opts})")
                size = path.stat().st_size
                where = str(path.relative_to(root))
            elif fmt == "duckdb":
                store.execute(f'CREATE TABLE "{name}" AS {select}')
                size, where = 0, db_path.name
            else:
                pk = next(c["name"] for c in t["columns"] if c["type"] == "id")
                _to_sqlite(con, select, sqlite_db, name, pk)
                sqlite_db.commit()
                size, where = 0, db_path.name
            report["tables"][name] = {"rows": rows, "file": where, "bytes": size,
                                      "group": t["group"], "seconds": round(time.time() - began, 2)}
            progress(f"  {name:<28} {rows:>12,} rows   {time.time() - began:6.1f}s")
    finally:
        if store is not None:
            store.close()
        if sqlite_db is not None:
            sqlite_db.close()
        con.close()
        shutil.rmtree(root / ".tmp", ignore_errors=True)
    if fmt in ("duckdb", "sqlite"):
        total = db_path.stat().st_size
    else:
        total = sum(v["bytes"] for v in report["tables"].values())
    report["bytes"], report["seconds"] = total, round(time.time() - started, 1)
    (root / "_blueprint.json").write_text(json.dumps({**bp, "rows": plan, "seed": seed}, indent=2), encoding="utf-8")
    (root / "README.txt").write_text(_readme(bp, report, plan), encoding="utf-8")
    return report


def _readme(bp: dict, report: dict, plan: dict) -> str:
    lines = [f"{bp['domain']} - generated data", "=" * 40, "", bp.get("description", ""), "",
             f"Format: {report['format']}    Seed: {report['seed']}    Rows: {sum(plan.values()):,}", "",
             "Tables:"]
    for t in bp["tables"]:
        lines.append(f"  {t['group']}/{t['name']:<24} {plan[t['name']]:>12,} rows  {t.get('description', '')}")
    lines += ["", "Every foreign key points at an existing row. The same seed makes the same data.",
              "To use it in Strata: Ontology > New ontology > give this folder as the data."]
    return "\n".join(lines) + "\n"


# ================================================================ the questions
def _ask_choice(ask, say, title: str, options: list[tuple], default: int | None = None) -> int:
    say(f"\n{title}")
    for k, opt in enumerate(options, 1):
        say(f"  {k}) {opt}")
    while True:
        raw = ask(f"Your choice [1-{len(options)}]" + (f" (Enter = {default})" if default else "") + ": ").strip()
        if not raw and default:
            return default - 1
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1
        say(f"Please choose a number from 1 to {len(options)}.")


def _find_env(env: dict | None) -> dict:
    merged: dict = {}
    for p in (HERE.parent / ".env", HERE / ".env", Path.cwd() / ".env"):
        merged.update(load_env(p))
    merged.update({k: v for k, v in os.environ.items() if k.startswith("EYQ_")})
    merged.update(env or {})
    return merged


def _parse_args(argv):
    p = argparse.ArgumentParser(
        description="Generate realistic related data for any domain, tiny to industry scale.")
    p.add_argument("--domain", help="the industry or domain, e.g. 'retail banking'")
    p.add_argument("--detail", choices=[d[0] for d in DETAILS], help="how many tables")
    p.add_argument("--scale", choices=[s[0] for s in SCALES], help="how much data")
    p.add_argument("--rows", type=int, help="rows in the largest table (instead of --scale)")
    p.add_argument("--format", choices=[f[0] for f in FORMATS], help="output format")
    p.add_argument("--out", help="folder to create the data in (default: data)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--blueprint", help="use a saved _blueprint.json instead of asking the AI")
    p.add_argument("--no-ai", action="store_true", help="use the built-in design, do not call an AI")
    p.add_argument("--model", help="the AI model/deployment name")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.add_argument("--force", action="store_true", help="do not stop for low disk space")
    return p.parse_args(argv)


def main(argv=None, input_fn=input, env=None, ai_factory=None, ai_available=None,
         secret_fn=getpass.getpass, out=print) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    say = out

    def ask(question: str = "") -> str:
        """Print the question, then read the answer (so it shows however input is read)."""
        if question.startswith("Your choice"):
            return input_fn(question)
        if question:
            say(question.rstrip())
        return input_fn("> ")
    say("\n  DATA GENERATOR - realistic related data for any domain\n"
        "  ------------------------------------------------------")
    interactive = not args.yes

    # 1. the domain
    domain = (args.domain or "").strip()
    while not domain:
        domain = ask("Which industry or domain should the data be about?\n"
                     "  (anything: pharma, retail banking, airline operations, ...): ").strip()
        if not domain:
            say("Please type a domain.")
    # 2. detail
    if args.detail:
        di = [d[0] for d in DETAILS].index(args.detail)
    elif interactive:
        di = _ask_choice(ask, say, "How detailed should the model be?",
                         [f"{d[1]:<15} about {d[2]} tables" for d in DETAILS], default=1)
    else:
        di = 1
    # 3. size — default Tiny/Small so demos stay light; use --scale for bigger runs
    if args.rows:
        largest, size_label = max(1, args.rows), f"{max(1, args.rows):,} rows in the largest table"
    elif args.scale:
        s = next(s for s in SCALES if s[0] == args.scale)
        largest, size_label = s[2], f"{s[1]} ({s[2]:,} rows in the largest table)"
    elif interactive:
        si = _ask_choice(ask, say, "How much data do you want?  (rows in the biggest table; the rest follow)",
                         [f"{s[1]:<15} {s[2]:>12,} rows" for s in SCALES], default=0)
        largest, size_label = SCALES[si][2], f"{SCALES[si][1]} ({SCALES[si][2]:,} rows in the largest table)"
    else:
        largest, size_label = SCALES[0][2], f"Tiny demo ({SCALES[0][2]:,} rows in the largest table)"
    # 4. format
    if args.format:
        fmt = args.format
    elif interactive:
        fmt = FORMATS[_ask_choice(ask, say, "What format should the data be in?",
                                  [f[1] for f in FORMATS], default=1)][0]
    else:
        fmt = "csv"
    # 5. where
    if args.out:
        base = args.out
    elif interactive:
        base = ask("\nWhere should the data folder go? [data]: ").strip() or "data"
    else:
        base = "data"

    # the AI
    cfg = _find_env(env)
    use_ai, client = False, None
    if args.no_ai or args.blueprint:
        use_ai = False
    elif ai_available is False:
        use_ai = False
    elif ai_available is True:
        use_ai = True
        client = ai_factory(endpoint=cfg.get("EYQ_INCUBATOR_ENDPOINT"), api_key=cfg.get("EYQ_INCUBATOR_KEY"),
                            model=args.model or cfg.get("EYQ_MODEL")) if ai_factory else None
    elif cfg.get("EYQ_INCUBATOR_ENDPOINT") and cfg.get("EYQ_INCUBATOR_KEY"):
        use_ai = True
    elif interactive:
        say("\nNo AI settings found (EYQ_INCUBATOR_ENDPOINT / EYQ_INCUBATOR_KEY in .env).")
        endpoint = ask("AI endpoint (press Enter to continue without AI): ").strip()
        if endpoint:
            cfg["EYQ_INCUBATOR_ENDPOINT"] = endpoint
            cfg["EYQ_INCUBATOR_KEY"] = secret_fn("AI key (typing is hidden): ").strip()
            cfg["EYQ_MODEL"] = (ask(f"Model name [{cfg.get('EYQ_MODEL') or 'gpt-5.2'}]: ").strip()
                                or cfg.get("EYQ_MODEL") or "gpt-5.2")
            use_ai = bool(cfg["EYQ_INCUBATOR_KEY"])
    if use_ai and client is None:
        client = (ai_factory or AIClient)(endpoint=cfg.get("EYQ_INCUBATOR_ENDPOINT"),
                                          api_key=cfg.get("EYQ_INCUBATOR_KEY"),
                                          model=args.model or cfg.get("EYQ_MODEL") or "gpt-5.2",
                                          api_version=cfg.get("EYQ_API_VERSION") or "2024-10-21")

    say("\n  Summary\n  -------"
        f"\n  Domain  : {domain}\n  Model   : {DETAILS[di][1]} (about {DETAILS[di][2]} tables)"
        f"\n  Size    : {size_label}\n  Format  : {fmt}\n  Folder  : {Path(base) / slug(domain)}"
        f"\n  Design  : {'by your AI model' if use_ai else 'built-in (no AI)'}\n")

    # the design
    if args.blueprint:
        bp = normalise_blueprint(json.loads(Path(args.blueprint).read_text(encoding="utf-8")))
        problems = validate_blueprint(bp)
        if problems:
            say("That blueprint is not usable: " + "; ".join(problems[:5]))
            return 2
        say(f"Using the saved design: {len(bp['tables'])} tables.")
    elif use_ai:
        say("Asking the AI to design the tables for this domain (about a minute) ...")
        try:
            bp = design_with_ai(domain, DETAILS[di][2], client, progress=say)
        except DesignError as exc:
            say(f"\nThe AI design failed ({exc}).\nUsing the built-in design instead.")
            bp = builtin_blueprint(domain, DETAILS[di][2])
    else:
        pack = _domain_pack(domain)
        if ai_available is False or args.no_ai:
            say(f"No AI is used: using the built-in {pack} design for this domain.")
        else:
            say(f"No AI is configured: using the built-in {pack} design for this domain.")
        bp = builtin_blueprint(domain, DETAILS[di][2])
    bp["domain"] = domain

    # the plan
    plan = plan_sizes(bp, largest)
    est = estimate(bp, largest, fmt)
    say(f"\n  {len(bp['tables'])} tables, {est['rows']:,} rows in all:")
    for t in ordered_tables(bp):
        say(f"    {t['group']:<14} {t['name']:<28} {plan[t['name']]:>13,} rows   {len(t['columns'])} columns")
    say(f"\n  About {human(est['bytes'])} on disk, around {human_time(est['seconds'])} to make.")
    free = free_bytes(base)
    if est["bytes"] * 1.3 > free and not args.force:
        say(f"\n  Not enough free disk space ({human(free)} free). Pick a smaller size or another folder.")
        return 2
    if interactive:
        if ask("\nCreate this data now? [Y/n]: ").strip().lower() in ("n", "no"):
            say("Nothing was created.")
            return 1

    say(f"\nGenerating into {Path(base) / slug(domain)} ...")
    try:
        report = generate(bp, base, fmt, largest, seed=args.seed, progress=say)
    except DesignError as exc:
        say(f"\nCould not generate: {exc}")
        return 2
    say(f"\nDone in {human_time(report['seconds'])}: {sum(v['rows'] for v in report['tables'].values()):,} rows, "
        f"{human(report['bytes'])}.\n  Folder: {report['folder']}\n"
        "  To use it in Strata: Ontology > New ontology > give this folder as the data.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
