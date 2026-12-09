"""Copy the live semantic catalogue into semantic.metric_definition.

Reads GET /api/sem/{oid} from the existing server. Does not change that server.

Usage:
    python -m backend.scripts.seed_metrics
"""

from __future__ import annotations

import json
import os
import urllib.request

from backend.app.db.engine import connect

OID = os.environ.get("STRATA_ONTOLOGY", "cpg")
BASE = os.environ.get("STRATA_API", "http://127.0.0.1:8000")


def _overview() -> dict:
    with urllib.request.urlopen(f"{BASE}/api/sem/{OID}", timeout=60) as resp:
        return json.loads(resp.read().decode())


def seed() -> int:
    cards = _overview().get("metrics") or []
    with connect() as con:
        for card in cards:
            name = card.get("name")
            if not name:
                continue
            metric_id = f"{OID}:{name}"
            con.execute(
                """
                INSERT INTO semantic.metric_definition
                    (metric_id, tenant_id, ontology_id, name, title, description,
                     status, unit, base_sql, value_expr)
                VALUES (%s, 'default', %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (metric_id) DO UPDATE SET
                    title = EXCLUDED.title,
                    status = EXCLUDED.status,
                    unit = EXCLUDED.unit,
                    value_expr = EXCLUDED.value_expr
                """,
                [
                    metric_id, OID, name,
                    card.get("title") or name,
                    card.get("description") or "",
                    card.get("status") or "proposed",
                    card.get("unit"),
                    f"SELECT count(*) FROM semantic.v_{name}" if name.endswith("_count") else None,
                    card.get("words") or card.get("expression"),
                ],
            )
            con.execute(
                """
                INSERT INTO semantic.metric_version (metric_id, version, title, value_expr)
                VALUES (%s, 1, %s, %s)
                ON CONFLICT (metric_id, version) DO NOTHING
                """,
                [metric_id, card.get("title") or name, card.get("words")],
            )
        con.commit()
        n = con.execute("SELECT count(*) AS n FROM semantic.metric_definition").fetchone()["n"]
    print(f"seeded {n} metric definitions")
    return int(n)


if __name__ == "__main__":
    seed()
