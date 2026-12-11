"""Live push of a published ontology + knowledge graph into a client's Neo4j.

Connect once (Bolt / Aura), then push thing nodes and proven links with
batched Cypher MERGE. Personal-data columns stay out (same rule as export).
Large tables are capped so Open-in-Neo4j finishes on Pharma-scale sources.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse, urlunparse

from knowledge_graph.build import qi
from knowledge_graph.explore import _k, _lbl, _neo_label, _neo_type, model

BATCH = 500
# Interactive "Open in Neo4j" — structure + sample instances (keep click snappy).
DEFAULT_CAP = 200
# Browser-transfer Cypher must stay snappy (Neo4j Browser paste / :source).
CYPHER_CAP = 2_000
# Hard ceiling for a single Open click so the UI does not hang on Pharma-scale sources.
OPEN_CAP = 280
TABLE = "platform_neo4j"
# Aura console keeps the user's web login; standalone browser.neo4j.io always
# asks for Bolt URI/password even when Aura is already signed in.
DEFAULT_BROWSER = "https://console.neo4j.io/"
_CYPHER_FILES: dict[str, Path] = {}
_BLOOM_COLORS = [
    "#FFE081", "#C990C0", "#F79767", "#57C7E3", "#F16667", "#D9C8AE",
    "#8DCC93", "#ECB5C9", "#4C8EDA", "#FFC454", "#DA7194", "#569480",
]


class Neo4jPushError(ValueError):
    """User-facing failure connecting to or writing Neo4j."""


# ---------------------------------------------------------------- crypto
def _secret() -> bytes:
    raw = (
        os.environ.get("STRATA_SECRET")
        or os.environ.get("STRATA_API_TOKEN")
        or os.environ.get("STRATA_API_TOKENS")
        or "strata-local-neo4j"
    )
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _encrypt(text: str) -> str:
    key = _secret()
    data = text.encode("utf-8")
    out = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    return base64.urlsafe_b64encode(out).decode("ascii")


def _decrypt(blob: str) -> str:
    key = _secret()
    data = base64.urlsafe_b64decode(blob.encode("ascii"))
    out = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    return out.decode("utf-8")


# ----------------------------------------------------------- persistence
def _ensure(graph) -> None:
    graph.con.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLE} (
            user_key TEXT PRIMARY KEY,
            uri TEXT NOT NULL,
            username TEXT NOT NULL,
            password_enc TEXT NOT NULL,
            database TEXT,
            updated_at TEXT,
            last_push_oid TEXT,
            last_push_ref TEXT,
            last_push_at TEXT,
            last_push_nodes INTEGER,
            last_push_rels INTEGER,
            last_push_truncated INTEGER
        )
    """)


def user_key(email: str | None) -> str:
    return (email or "").strip().lower() or "local"


LOCAL_URI = "bolt://127.0.0.1:7687"
LOCAL_USER = "neo4j"
LOCAL_PASSWORD = ""  # matches docker NEO4J_AUTH=none
LOCAL_BROWSER = "http://127.0.0.1:7474/browser/"
LOCAL_BLOOM = "http://127.0.0.1:7474/bloom/"
LOCAL_CONTAINER = "strata-neo4j"


def env_configured() -> bool:
    uri = (os.environ.get("STRATA_NEO4J_URI") or "").strip()
    if not uri:
        return False
    # Local auth-none is configured with URI alone; Aura needs a password.
    if _is_local_uri(uri):
        return True
    pw = os.environ.get("STRATA_NEO4J_PASSWORD")
    return pw is not None and pw != ""


def _is_local_uri(uri: str) -> bool:
    u = (uri or "").lower()
    return "127.0.0.1" in u or "localhost" in u


def browser_base(uri: str | None = None) -> str:
    override = (os.environ.get("STRATA_NEO4J_BROWSER_URL") or "").strip()
    if override:
        return override.rstrip("/") + "/"
    if uri and _is_local_uri(uri):
        return LOCAL_BROWSER
    return DEFAULT_BROWSER


def explore_cypher(ref: str) -> str:
    """Connected subgraph — nodes + relationships (not floating labels alone)."""
    safe = str(ref).replace("\\", "\\\\").replace("'", "\\'")
    return (
        f"MATCH (n)-[r]-(m) "
        f"WHERE n.strata_ref = '{safe}' AND m.strata_ref = '{safe}' "
        f"RETURN n, r, m LIMIT 80"
    )


def _bloom_reachable(url: str) -> bool:
    """True when a Bloom UI answers (Community Docker /bloom returns Neo.ClientError)."""
    try:
        import urllib.error
        import urllib.request
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=2) as resp:
            body = (resp.read(200) or b"").decode("utf-8", "ignore")
            ctype = (resp.headers.get("Content-Type") or "").lower()
            # Real Bloom serves HTML; Community answers JSON {"errors":[{"code":"…Not Found"}]}
            if "json" in ctype or body.lstrip().startswith("{") and "Not Found" in body:
                return False
            return 200 <= getattr(resp, "status", 200) < 400
    except Exception:  # noqa: BLE001
        return False


def bloom_base(uri: str | None = None) -> str | None:
    """Bloom URL only when Bloom is actually available (not Community Docker)."""
    override = (os.environ.get("STRATA_NEO4J_BLOOM_URL") or "").strip()
    if override:
        return override.rstrip("/") + "/"
    # Aura console hosts Bloom; local Community neo4j:5 does not.
    if uri and "databases.neo4j.io" in (uri or "").lower():
        return "https://console.neo4j.io/"
    return None


def bloom_url_for(ref: str, uri: str | None = None) -> str | None:
    """Deep-link Bloom when the product is present — never a 404 JSON page."""
    base = bloom_base(uri)
    if not base:
        # Optional local Desktop/Enterprise install: only if /bloom serves UI.
        if uri is None or _is_local_uri(uri or LOCAL_URI):
            if _bloom_reachable(LOCAL_BLOOM):
                base = LOCAL_BLOOM
            else:
                return None
        else:
            return None
    if "console.neo4j.io" in base:
        return base
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}search={quote(f'strata_ref:{ref}')}"


def browser_url_for(ref: str, uri: str | None = None) -> str:
    """Open Neo4j Browser / Aura for the instance we just loaded."""
    base = browser_base(uri)
    explore = explore_cypher(ref)
    if "browser.neo4j.io" in base:
        tip = f"// Strata transferred {ref}\n{explore}"
        sep = "&" if "?" in base else "?"
        return f"{base}{sep}cmd=edit&arg={quote(tip)}"
    if _is_local_uri(base) or base.rstrip("/").startswith(LOCAL_BROWSER.rstrip("/")):
        return (
            f"{LOCAL_BROWSER}?dbms={quote(LOCAL_URI)}&db=neo4j"
            f"&cmd=edit&arg={quote(explore)}"
        )
    return base


def status(graph, email: str | None) -> dict:
    _ensure(graph)
    key = user_key(email)
    row = graph.con.execute(
        f"SELECT uri, username, database, updated_at, last_push_oid, last_push_ref, "
        f"last_push_at, last_push_nodes, last_push_rels, last_push_truncated "
        f"FROM {TABLE} WHERE user_key = ?",
        [key],
    ).fetchone()
    out = {
        "connected": bool(row) or env_configured(),
        "env_configured": env_configured(),
        "browser_url": browser_base((row[0] if row else None) or LOCAL_URI),
        "auto_local": True,
    }
    if not row:
        return out
    out.update({
        "uri": _redact_uri(row[0]),
        "username": row[1],
        "database": row[2],
        "updated_at": row[3],
        "last_push": None if not row[4] else {
            "ontology_id": row[4],
            "ref": row[5],
            "at": row[6],
            "nodes": row[7] or 0,
            "relationships": row[8] or 0,
            "truncated": bool(row[9]),
        },
    })
    return out


def _env_creds() -> dict | None:
    uri = (os.environ.get("STRATA_NEO4J_URI") or "").strip()
    if not uri:
        return None
    password = os.environ.get("STRATA_NEO4J_PASSWORD")
    if password is None:
        password = ""
    # Aura / remote requires a real password; local auth-none may be empty.
    if not _is_local_uri(uri) and password == "":
        return None
    username = (os.environ.get("STRATA_NEO4J_USER") or "neo4j").strip()
    database = (os.environ.get("STRATA_NEO4J_DATABASE") or "").strip() or None
    clean, db_from_uri = _normalize_uri(uri, username, password, allow_empty_password=_is_local_uri(uri))
    return {
        "uri": clean,
        "username": username,
        "password": password,
        "database": database or db_from_uri,
    }


def _probe_creds(creds: dict) -> bool:
    driver = _driver(creds["uri"], creds["username"], creds["password"])
    try:
        driver.verify_connectivity()
        kwargs = {"database": creds["database"]} if creds.get("database") else {}
        with driver.session(**kwargs) as session:
            session.run("RETURN 1 AS ok").consume()
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        driver.close()


def ensure_local_neo4j() -> dict:
    """Start (or reuse) the Strata Docker Neo4j and return Bolt creds. No UI login."""
    creds = {
        "uri": LOCAL_URI,
        "username": LOCAL_USER,
        "password": LOCAL_PASSWORD,
        "database": None,
    }
    if _probe_creds(creds):
        return creds

    # Bring the container up (Docker Desktop must be running).
    import subprocess
    import time

    try:
        subprocess.run(
            ["docker", "start", LOCAL_CONTAINER],
            check=False, capture_output=True, text=True, timeout=60,
        )
        inspect = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", LOCAL_CONTAINER],
            check=False, capture_output=True, text=True, timeout=30,
        )
        if inspect.stdout.strip().lower() != "true":
            subprocess.run(
                [
                    "docker", "run", "-d", "--name", LOCAL_CONTAINER,
                    "-p", "7474:7474", "-p", "7687:7687",
                    "-e", "NEO4J_AUTH=none", "neo4j:5",
                ],
                check=False, capture_output=True, text=True, timeout=180,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Neo4jPushError(
            "Could not start local Neo4j. Start Docker Desktop, then click Open in Neo4j again."
        ) from exc

    for _ in range(40):
        if _probe_creds(creds):
            return creds
        time.sleep(1.5)
    raise Neo4jPushError(
        "Local Neo4j did not become ready. Check Docker (container strata-neo4j) and retry."
    )


def _load_creds(graph, email: str | None) -> dict:
    """Server env, saved Bolt, or auto local Neo4j — never ask the end user."""
    env = _env_creds()
    if env and _probe_creds(env):
        return env

    _ensure(graph)
    key = user_key(email)
    row = graph.con.execute(
        f"SELECT uri, username, password_enc, database FROM {TABLE} WHERE user_key = ?",
        [key],
    ).fetchone()
    if row and row[0] and row[0] != "env":
        saved = {
            "uri": row[0],
            "username": row[1],
            "password": _decrypt(row[2]),
            "database": row[3],
        }
        if _probe_creds(saved):
            return saved

    return ensure_local_neo4j()


def _cypher_escape(value: Any) -> str:
    if value is None:
        return "null"
    text = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{text}'"


def build_transfer_cypher(layer, ontology_id: str, *, ref: str,
                          cap: int = CYPHER_CAP) -> dict[str, Any]:
    """Capped MERGE Cypher the user can run in Neo4j Browser (already logged in)."""
    m = model(layer, ontology_id)
    graph = layer.graph
    problems = list(m.get("problems") or [])
    lines = [
        f"// Strata → Neo4j transfer for {ref}",
        f"// Cap: {cap} rows per thing / link. Re-run Open in Neo4j to refresh.",
        f"// In Neo4j Browser: open this file or paste and click Run (play).",
        "",
    ]
    nodes = 0
    rels = 0
    truncated = False

    for s in m["sets"].values():
        if not s.get("key"):
            continue
        label = _neo_label(s["thing"])
        sql = (
            f"SELECT {_k(s)} AS id, {_lbl(s)} AS name "
            f"FROM {s['ref']} WHERE {_k(s)} IS NOT NULL LIMIT {int(cap) + 1}"
        )
        try:
            rows = graph.sql(sql)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{s['thing']}: {str(exc)[:160]}")
            continue
        if len(rows) > cap:
            truncated = True
            rows = rows[:cap]
        if not rows:
            continue
        lines.append(f"// --- {s['thing']} ({len(rows)} nodes) ---")
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i + BATCH]
            maps = ",\n  ".join(
                "{id: " + _cypher_escape(r[0]) + ", name: " + _cypher_escape(r[1]) + "}"
                for r in chunk
            )
            lines.append(
                f"UNWIND [\n  {maps}\n] AS row\n"
                f"MERGE (n:`{label}` {{strata_id: row.id, strata_ref: {_cypher_escape(ref)}}})\n"
                f"SET n.name = row.name, n.strata_thing = {_cypher_escape(s['thing'])};\n"
            )
            nodes += len(chunk)

    for link in m["links"]:
        child, parent = m["sets"].get(link["child"]), m["sets"].get(link["parent"])
        if not child or not parent or not child.get("key") or not parent.get("key"):
            continue
        child_label = _neo_label(child["thing"])
        parent_label = _neo_label(parent["thing"])
        rtype = _neo_type(f"{link['from_thing']} to {link['to_thing']}")
        sql = f"""
            SELECT {_k(child, 'c')} AS sid, {_k(parent, 'p')} AS tid
            FROM {child['ref']} c
            JOIN {parent['ref']} p
              ON CAST(c.{qi(link['child_col'])} AS VARCHAR)
               = CAST(p.{qi(link['parent_col'])} AS VARCHAR)
            WHERE {_k(child, 'c')} IS NOT NULL AND {_k(parent, 'p')} IS NOT NULL
            LIMIT {int(cap) + 1}
        """
        try:
            rows = graph.sql(sql)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{link.get('key')}: {str(exc)[:160]}")
            continue
        if len(rows) > cap:
            truncated = True
            rows = rows[:cap]
        if not rows:
            continue
        lines.append(f"// --- link {rtype} ({len(rows)}) ---")
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i + BATCH]
            maps = ",\n  ".join(
                "{s: " + _cypher_escape(a) + ", t: " + _cypher_escape(b) + "}" for a, b in chunk
            )
            ref_lit = _cypher_escape(ref)
            lines.append(
                "UNWIND [\n  " + maps + "\n] AS row\n"
                f"MATCH (a:`{child_label}` {{strata_id: row.s, strata_ref: {ref_lit}}})\n"
                f"MATCH (b:`{parent_label}` {{strata_id: row.t, strata_ref: {ref_lit}}})\n"
                f"MERGE (a)-[r:`{rtype}` {{strata_ref: {ref_lit}}}]->(b);\n"
            )
            rels += len(chunk)

    if nodes == 0:
        detail = "; ".join(problems[:3]) if problems else "no keyed entity tables returned rows"
        raise Neo4jPushError(
            f"No knowledge graph data to send for {ontology_id!r} ({detail}). "
            "Check that the ontology sources are connected and readable."
        )

    lines.append(
        f"\n// Explore:\n"
        f"{explore_cypher(ref)};\n"
    )
    return {
        "cypher": "\n".join(lines),
        "nodes": nodes,
        "relationships": rels,
        "truncated": truncated,
        "problems": problems,
        "ref": ref,
    }


def store_cypher_file(cypher: str, ontology_id: str) -> tuple[str, Path]:
    token = uuid.uuid4().hex
    path = Path(tempfile.gettempdir()) / f"strata-{ontology_id}-{token}.cypher"
    path.write_text(cypher, encoding="utf-8")
    _CYPHER_FILES[token] = path
    # Keep the cache from growing forever.
    if len(_CYPHER_FILES) > 40:
        old = next(iter(_CYPHER_FILES))
        old_path = _CYPHER_FILES.pop(old, None)
        if old_path:
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                pass
    return token, path


def take_cypher_file(token: str) -> Path | None:
    return _CYPHER_FILES.get(token)


def store_bloom_perspective(perspective: dict, ontology_id: str) -> tuple[str, Path]:
    token = uuid.uuid4().hex
    path = Path(tempfile.gettempdir()) / f"strata-{ontology_id}-{token}.bloom-perspective"
    path.write_text(json.dumps(perspective, indent=2), encoding="utf-8")
    _CYPHER_FILES[token] = path  # same short-lived download cache
    if len(_CYPHER_FILES) > 40:
        old = next(iter(_CYPHER_FILES))
        old_path = _CYPHER_FILES.pop(old, None)
        if old_path:
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                pass
    return token, path


def bloom_perspective_for(creds: dict, ref: str, ontology_name: str) -> dict:
    """Bloom perspective matching this ontology's labels / relationships in Neo4j."""
    safe = str(ref)
    labels: list[str] = []
    rels: list[str] = []
    driver = _driver(creds["uri"], creds["username"], creds["password"])
    try:
        kwargs = {"database": creds["database"]} if creds.get("database") else {}
        with driver.session(**kwargs) as session:
            rows = session.run(
                "MATCH (n) WHERE n.strata_ref = $ref "
                "UNWIND labels(n) AS lab RETURN DISTINCT lab ORDER BY lab",
                ref=safe,
            )
            labels = [r["lab"] for r in rows if r["lab"] and r["lab"] != "StrataOntology"]
            rows = session.run(
                "MATCH ()-[r]->() WHERE r.strata_ref = $ref "
                "RETURN DISTINCT type(r) AS t ORDER BY t",
                ref=safe,
            )
            rels = [r["t"] for r in rows if r["t"]]
    finally:
        driver.close()

    now = datetime.now(timezone.utc).strftime("%a %b %d %Y")
    categories = [{
        "id": 0, "name": "Other", "color": "#6B6B6B", "size": 1, "icon": "no-icon",
        "labels": [], "properties": [], "hiddenLabels": [], "caption": [""],
    }]
    for i, lab in enumerate(labels[:40], start=1):
        categories.append({
            "id": i,
            "name": lab,
            "color": _BLOOM_COLORS[(i - 1) % len(_BLOOM_COLORS)],
            "size": 1,
            "icon": "no-icon",
            "labels": [lab],
            "properties": [
                {"name": "name", "exclude": False, "isCaption": True, "dataType": "string"},
                {"name": "strata_ref", "exclude": False, "isCaption": False, "dataType": "string"},
                {"name": "strata_id", "exclude": False, "isCaption": False, "dataType": "string"},
            ],
            "hiddenLabels": [],
            "caption": [""],
            "createdAt": now,
            "lastEditedAt": now,
        })
    relationship_types = [{
        "name": t, "id": t, "size": 1,
        "color": _BLOOM_COLORS[i % len(_BLOOM_COLORS)],
    } for i, t in enumerate(rels[:60])]

    explore = explore_cypher(ref)
    return {
        "name": f"Strata · {ontology_name} ({ref})",
        "id": str(uuid.uuid4()),
        "categories": categories,
        "categoryIndex": max(0, len(categories) - 1),
        "relationshipTypes": relationship_types,
        "palette": {"colors": list(_BLOOM_COLORS), "currentIndex": 0},
        "createdAt": now,
        "lastEditedAt": now,
        "templates": [{
            "name": "Show this ontology knowledge graph",
            "id": f"tmpl:{uuid.uuid4().hex[:12]}",
            "createdAt": now,
            "text": "show strata ontology graph",
            "cypher": explore.replace("LIMIT 80", "LIMIT 200"),
            "params": [],
            "hasCypherErrors": False,
        }],
        "hiddenRelationshipTypes": [],
        "hiddenCategories": [],
        "hideUncategorisedData": False,
        "version": "1.2.1",
    }


def open_in_neo4j(
    layer,
    email: str | None,
    ontology_id: str,
    *,
    version: int | None = None,
    cap: int = DEFAULT_CAP,
    uri: str | None = None,
    username: str | None = None,
    password: str | None = None,
    database: str | None = None,
) -> dict:
    """One-click: load ontology + KG into Neo4j and return a Browser URL.

    No end-user credential form. Uses server env, else auto local Docker Neo4j.
    Optional uri/password are admin/API only.
    """
    from ontology import registry as reg

    graph = layer.graph
    meta = reg.get(graph, ontology_id)
    ver = version or meta.get("live_version")
    if not ver:
        raise Neo4jPushError(
            f"{ontology_id!r} is not published yet. Publish it, then open it in Neo4j."
        )
    ref = f"{ontology_id}@v{ver}"
    explore = explore_cypher(ref)

    if uri and password is not None and password != "":
        connect(
            graph, email,
            uri=uri,
            username=(username or "neo4j").strip() or "neo4j",
            password=password,
            database=database,
        )

    # Resolve Bolt (env / saved / auto local) then push — always automatic.
    # Skip .cypher backup on the hot path (it double-scanned large tables).
    creds = _load_creds(graph, email)
    push_cap = min(int(cap or DEFAULT_CAP), OPEN_CAP)
    pushed = push(
        layer, email, ontology_id, cap=push_cap, version=int(ver),
        include_source_graphs=False,
    )
    browser = browser_url_for(ref, creds.get("uri"))
    bloom = bloom_url_for(ref, creds.get("uri"))
    onto_name = meta.get("name") or ontology_id
    perspective_url = None
    bloom_search = f"strata_ref:{ref}"
    try:
        perspective = bloom_perspective_for(creds, ref, onto_name)
        token, _path = store_bloom_perspective(perspective, ontology_id)
        # Path is relative to API_BASE (/api) — do not prefix /api again.
        perspective_url = f"/platforms/neo4j/bloom/{token}"
    except Exception:  # noqa: BLE001 — Browser still works if perspective fails
        perspective_url = None

    is_local = _is_local_uri(creds.get("uri") or LOCAL_URI)
    is_aura = "databases.neo4j.io" in (creds.get("uri") or "").lower()
    hint = (
        f"Loaded {pushed['nodes']} nodes and {pushed['relationships']} relationships "
        f"into Neo4j as {ref}. Browser shows the connected knowledge graph."
    )
    if is_aura and bloom:
        hint += " Open Bloom in Aura and import the Strata perspective (or search "
        hint += f"“{bloom_search}”)."
    elif is_local:
        hint += (
            " Local Docker has no Bloom UI — download the Bloom perspective, open "
            "Neo4j Desktop or Aura Bloom against this data, Import Perspective, "
            f"then search “{bloom_search}” (or run the saved template)."
        )
    elif bloom:
        hint += " Open Bloom and import the Strata perspective for this ontology."

    return {
        "ok": True,
        "mode": "pushed",
        "needs_connection": False,
        "pushed": True,
        "ontology_id": ontology_id,
        "ref": ref,
        "browser_url": browser,
        "bloom_url": bloom,
        "bloom_perspective_url": perspective_url,
        "bloom_search": bloom_search,
        "bolt_uri": creds.get("uri") or LOCAL_URI,
        "nodes": pushed["nodes"],
        "relationships": pushed["relationships"],
        "truncated": pushed["truncated"],
        "explore": explore,
        "hint": hint,
    }


def _save_creds(graph, email: str | None, uri: str, username: str, password: str,
                database: str | None) -> None:
    _ensure(graph)
    key = user_key(email)
    now = datetime.now(timezone.utc).isoformat()
    with graph.lock:
        graph.con.execute(
            f"""
            INSERT INTO {TABLE} (user_key, uri, username, password_enc, database, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_key) DO UPDATE SET
              uri = excluded.uri,
              username = excluded.username,
              password_enc = excluded.password_enc,
              database = excluded.database,
              updated_at = excluded.updated_at
            """,
            [key, uri, username, _encrypt(password), database, now],
        )


def _save_push(graph, email: str | None, oid: str, ref: str, nodes: int, rels: int,
               truncated: bool) -> None:
    _ensure(graph)
    key = user_key(email)
    now = datetime.now(timezone.utc).isoformat()
    with graph.lock:
        exists = graph.con.execute(
            f"SELECT 1 FROM {TABLE} WHERE user_key = ?", [key]
        ).fetchone()
        if exists:
            graph.con.execute(
                f"""
                UPDATE {TABLE}
                SET last_push_oid = ?, last_push_ref = ?, last_push_at = ?,
                    last_push_nodes = ?, last_push_rels = ?, last_push_truncated = ?
                WHERE user_key = ?
                """,
                [oid, ref, now, nodes, rels, 1 if truncated else 0, key],
            )
        else:
            # Env-configured Bolt: no saved password row — keep a status stub only.
            graph.con.execute(
                f"""
                INSERT INTO {TABLE}
                  (user_key, uri, username, password_enc, database, updated_at,
                   last_push_oid, last_push_ref, last_push_at,
                   last_push_nodes, last_push_rels, last_push_truncated)
                VALUES (?, 'env', 'env', ?, NULL, ?, ?, ?, ?, ?, ?, ?)
                """,
                [key, _encrypt(""), now, oid, ref, now, nodes, rels, 1 if truncated else 0],
            )


def disconnect(graph, email: str | None) -> dict:
    _ensure(graph)
    with graph.lock:
        graph.con.execute(f"DELETE FROM {TABLE} WHERE user_key = ?", [user_key(email)])
    return {"connected": False}


# -------------------------------------------------------------- connection
_AURA_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.I,
)


def _normalize_uri(
    uri: str,
    username: str,
    password: str,
    *,
    allow_empty_password: bool = False,
) -> tuple[str, str | None]:
    raw = (uri or "").strip()
    if not raw:
        raise Neo4jPushError("Neo4j URI is required (for example neo4j+s://xxxx.databases.neo4j.io).")
    if "://" not in raw:
        raw = f"neo4j://{raw}"
    u = urlparse(raw)
    scheme = (u.scheme or "neo4j").lower()
    if scheme not in ("neo4j", "neo4j+s", "neo4j+ssc", "bolt", "bolt+s", "bolt+ssc"):
        raise Neo4jPushError(
            f"Unsupported Neo4j URI scheme {scheme!r}. Use bolt://, neo4j:// or neo4j+s://."
        )
    if not u.hostname:
        raise Neo4jPushError("Neo4j URI must include a host.")
    host = u.hostname
    # Aura Connect sometimes copies only the instance id — finish the hostname.
    if _AURA_UUID.match(host) and "." not in host:
        host = f"{host}.databases.neo4j.io"
        if scheme in ("neo4j", "bolt"):
            scheme = "neo4j+s"
    q = parse_qs(u.query)
    database = (q.get("database") or [None])[0]
    # Credentials are passed separately to the driver; strip any embedded auth.
    clean = urlunparse((scheme, host + (f":{u.port}" if u.port else ""), "", "", "", ""))
    if not (username or "").strip():
        raise Neo4jPushError("Neo4j username is required.")
    local = allow_empty_password or _is_local_uri(clean)
    if (password is None or password == "") and not local:
        raise Neo4jPushError("Neo4j password is required.")
    return clean, database


def _redact_uri(uri: str) -> str:
    u = urlparse(uri)
    host = u.hostname or ""
    port = f":{u.port}" if u.port else ""
    return f"{u.scheme}://{host}{port}"


def _driver(uri: str, username: str, password: str | None):
    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise Neo4jPushError("install the neo4j driver:  pip install neo4j") from exc
    # NEO4J_AUTH=none → auth=None; otherwise (user, password).
    if password is None or password == "":
        auth = None
    else:
        auth = (username, password)
    return GraphDatabase.driver(uri, auth=auth)


def connect(graph, email: str | None, uri: str, username: str, password: str,
            database: str | None = None) -> dict:
    """Verify Bolt credentials and remember them for this user."""
    clean, db_from_uri = _normalize_uri(uri, username, password)
    database = (database or db_from_uri or "").strip() or None
    driver = _driver(clean, username.strip(), password)
    try:
        driver.verify_connectivity()
        kwargs = {"database": database} if database else {}
        with driver.session(**kwargs) as session:
            session.run("RETURN 1 AS ok").consume()
    except Neo4jPushError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise Neo4jPushError(_friendly_neo_error(exc)) from exc
    finally:
        driver.close()
    _save_creds(graph, email, clean, username.strip(), password, database)
    return status(graph, email)


def _friendly_neo_error(exc: Exception) -> str:
    msg = str(exc)
    low = msg.lower()
    if "unauthorized" in low or "authentication" in low:
        return "Neo4j login failed: check username and password."
    if (
        "unable to connect" in low
        or "couldn't connect" in low
        or "could not connect" in low
        or "connection refused" in low
        or "actively refused" in low
        or "timed out" in low
        or "failed to establish connection" in low
    ):
        return "Cannot reach Neo4j. Check the URI, network, and that the database is running."
    if "routing" in low and "failed" in low:
        return "Neo4j routing failed. For Aura use neo4j+s://…; for a single instance try bolt://…"
    return f"Neo4j error: {msg[:240]}"


# ------------------------------------------------------------------- push
def push(layer, email: str | None, ontology_id: str, *,
         cap: int = DEFAULT_CAP, version: int | None = None,
         include_source_graphs: bool = False) -> dict:
    """Push ontology model markers + KG instances into Neo4j."""
    from ontology import registry as reg

    graph = layer.graph
    meta = reg.get(graph, ontology_id)
    live = meta.get("live_version")
    ver = version or live
    if not ver:
        raise Neo4jPushError(
            f"{ontology_id!r} is not published yet. Publish it, then open it in Neo4j."
        )
    ref = f"{ontology_id}@v{ver}"
    creds = _load_creds(graph, email)
    m = model(layer, ontology_id)
    if m.get("problems"):
        # Still try; problems are often non-fatal DESCRIBE issues.
        pass

    driver = _driver(creds["uri"], creds["username"], creds["password"])
    kwargs = {"database": creds["database"]} if creds.get("database") else {}
    nodes = 0
    rels = 0
    truncated = False
    try:
        with driver.session(**kwargs) as session:
            session.run(
                """
                MERGE (o:StrataOntology {strata_ref: $ref})
                SET o.ontology_id = $oid,
                    o.name = $name,
                    o.version = $version,
                    o.pushed_at = datetime()
                """,
                ref=ref, oid=ontology_id, name=m["ontology"].get("name") or ontology_id,
                version=int(ver),
            ).consume()

            for s in m["sets"].values():
                if not s["key"]:
                    continue
                n, trunc = _push_set(session, graph, s, ref, cap)
                nodes += n
                truncated = truncated or trunc

            for link in m["links"]:
                c, p = m["sets"].get(link["child"]), m["sets"].get(link["parent"])
                if not c or not p or not c["key"] or not p["key"]:
                    continue
                r, trunc = _push_link(session, graph, link, c, p, ref, cap)
                rels += r
                truncated = truncated or trunc

            if include_source_graphs:
                for source, q in m.get("graphs", {}).items():
                    n, r, trunc = _push_source_graph(session, graph, source, q, ref, cap)
                    nodes += n
                    rels += r
                    truncated = truncated or trunc
    except Neo4jPushError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise Neo4jPushError(_friendly_neo_error(exc)) from exc
    finally:
        driver.close()

    _save_push(graph, email, ontology_id, ref, nodes, rels, truncated)
    return {
        "ok": True,
        "ontology_id": ontology_id,
        "ref": ref,
        "nodes": nodes,
        "relationships": rels,
        "truncated": truncated,
        "cap": cap,
        "uri": _redact_uri(creds["uri"]),
        "browser_hint": "Open Neo4j Browser / Aura and run: MATCH (n) WHERE n.strata_ref = '"
                        + ref + "' RETURN n LIMIT 50",
    }


def _safe_prop(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"p_{cleaned}"
    return cleaned[:60]


def _push_set(session, graph, s: dict, ref: str, cap: int) -> tuple[int, bool]:
    label = _neo_label(s["thing"])
    cols = [f["column"] for f in s["fields"] if not f.get("personal") and f["column"] != s.get("label")]
    # Keep property list small for Cypher map size.
    cols = cols[:12]
    select_parts = [_k(s) + " AS id", _lbl(s) + " AS name"]
    for c in cols:
        select_parts.append(f"CAST({qi(c)} AS VARCHAR) AS {_safe_prop(c)}")
    sql = f"SELECT {', '.join(select_parts)} FROM {s['ref']} WHERE {_k(s)} IS NOT NULL LIMIT {int(cap) + 1}"
    rows = graph.sql(sql)
    truncated = len(rows) > cap
    rows = rows[:cap]
    if not rows:
        return 0, False

    prop_keys = ["name"] + [_safe_prop(c) for c in cols]
    written = 0
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        payload = []
        for row in chunk:
            props: dict[str, Any] = {"name": row[1]}
            for idx, key in enumerate(prop_keys[1:], start=2):
                val = row[idx] if idx < len(row) else None
                if val is not None and str(val) != "":
                    props[key] = str(val)[:500]
            payload.append({"id": str(row[0]), "props": props})
        cypher = f"""
        UNWIND $rows AS row
        MERGE (n:`{label}` {{strata_id: row.id, strata_ref: $ref}})
        SET n += row.props,
            n.strata_thing = $thing,
            n.strata_set = $member
        """
        session.run(cypher, rows=payload, ref=ref, thing=s["thing"], member=s["member"]).consume()
        written += len(payload)
    return written, truncated


def _push_link(session, graph, link: dict, child: dict, parent: dict,
               ref: str, cap: int) -> tuple[int, bool]:
    child_label = _neo_label(child["thing"])
    parent_label = _neo_label(parent["thing"])
    rtype = _neo_type(f"{link['from_thing']} to {link['to_thing']}")
    sql = f"""
        SELECT {_k(child, 'c')} AS sid, {_k(parent, 'p')} AS tid
        FROM {child['ref']} c
        JOIN {parent['ref']} p
          ON CAST(c.{qi(link['child_col'])} AS VARCHAR) = CAST(p.{qi(link['parent_col'])} AS VARCHAR)
        WHERE {_k(child, 'c')} IS NOT NULL AND {_k(parent, 'p')} IS NOT NULL
        LIMIT {int(cap) + 1}
    """
    rows = graph.sql(sql)
    truncated = len(rows) > cap
    rows = rows[:cap]
    if not rows:
        return 0, False

    written = 0
    for i in range(0, len(rows), BATCH):
        chunk = [{"s": str(a), "t": str(b)} for a, b in rows[i:i + BATCH]]
        cypher = f"""
        UNWIND $rows AS row
        MATCH (a:`{child_label}` {{strata_id: row.s, strata_ref: $ref}})
        MATCH (b:`{parent_label}` {{strata_id: row.t, strata_ref: $ref}})
        MERGE (a)-[r:`{rtype}` {{strata_ref: $ref}}]->(b)
        SET r.strata_link = $link
        """
        session.run(cypher, rows=chunk, ref=ref, link=link.get("key") or rtype).consume()
        written += len(chunk)
    return written, truncated


def _push_source_graph(session, graph, source: str, q: dict, ref: str,
                       cap: int) -> tuple[int, int, bool]:
    """RDF / triple sources attached as graph tables."""
    entities = graph.sql(
        f"SELECT id, label, coalesce(nullif(type, ''), 'Entity') AS type "
        f"FROM ({q['entities']}) LIMIT {int(cap) + 1}"
    )
    truncated = len(entities) > cap
    entities = entities[:cap]
    nodes = 0
    for i in range(0, len(entities), BATCH):
        chunk = [
            {"id": str(r[0]), "name": str(r[1] or r[0]), "label": _neo_label(str(r[2] or "Entity"))}
            for r in entities[i:i + BATCH]
        ]
        # Dynamic label per row via APOC would be nicer; without APOC use Entity + type prop.
        session.run(
            """
            UNWIND $rows AS row
            MERGE (n:StrataEntity {strata_id: row.id, strata_ref: $ref})
            SET n.name = row.name, n.strata_thing = row.label, n.source = $source
            """,
            rows=chunk, ref=ref, source=source,
        ).consume()
        nodes += len(chunk)

    triples = graph.sql(
        f"SELECT h, t, upper(regexp_replace(regexp_extract(rel, '([^/#:]+)$', 1),"
        f" '[^A-Za-z0-9]+', '_', 'g')) AS typ "
        f"FROM ({q['triples']}) LIMIT {int(cap) + 1}"
    )
    truncated = truncated or len(triples) > cap
    triples = triples[:cap]
    rels = 0
    for i in range(0, len(triples), BATCH):
        chunk = [
            {"s": str(r[0]), "t": str(r[1]), "typ": _neo_type(str(r[2] or "LINKED_TO"))}
            for r in triples[i:i + BATCH]
        ]
        # Relationship type must be static in Cypher without APOC — use LINKED_TO + property.
        session.run(
            """
            UNWIND $rows AS row
            MATCH (a:StrataEntity {strata_id: row.s, strata_ref: $ref})
            MATCH (b:StrataEntity {strata_id: row.t, strata_ref: $ref})
            MERGE (a)-[r:LINKED_TO {strata_ref: $ref, strata_type: row.typ}]->(b)
            """,
            rows=chunk, ref=ref,
        ).consume()
        rels += len(chunk)
    return nodes, rels, truncated
