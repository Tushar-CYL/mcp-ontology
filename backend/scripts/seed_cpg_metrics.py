"""Load the governed CPG metrics (``backend/app/seed/cpg_metrics.json``).

The Postgres demo database got these from a running API (``seed_metrics``).
This reads the same rows from a file, so a machine with only the embedded
database (or a fresh one) gets the CPG demo's metrics without a server.

    python -m backend.scripts.seed_cpg_metrics
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.app.db.engine import connect

SEED = Path(__file__).resolve().parents[1] / "app" / "seed" / "cpg_metrics.json"

_DEF = ("metric_id", "tenant_id", "ontology_id", "name", "title", "description",
        "status", "unit", "base_sql", "value_expr", "dimension", "dimension2")
_VER = ("metric_id", "version", "title", "value_expr")


def seed() -> int:
    data = json.loads(SEED.read_text(encoding="utf-8"))
    with connect() as con:
        for row in data["metric_definition"]:
            con.execute(
                f"INSERT INTO semantic.metric_definition ({', '.join(_DEF)}) "
                f"VALUES ({', '.join(['%s'] * len(_DEF))}) "
                "ON CONFLICT (metric_id) DO UPDATE SET title = EXCLUDED.title, status = EXCLUDED.status, "
                "unit = EXCLUDED.unit, base_sql = EXCLUDED.base_sql, value_expr = EXCLUDED.value_expr, "
                "dimension = EXCLUDED.dimension, dimension2 = EXCLUDED.dimension2",
                [row.get(c) for c in _DEF])
        for row in data["metric_version"]:
            con.execute(
                f"INSERT INTO semantic.metric_version ({', '.join(_VER)}) "
                f"VALUES ({', '.join(['%s'] * len(_VER))}) ON CONFLICT (metric_id, version) DO NOTHING",
                [row.get(c) for c in _VER])
        con.commit()
        n = con.execute("SELECT count(*) AS n FROM semantic.metric_definition "
                        "WHERE ontology_id = %s", [data["ontology"]]).fetchone()["n"]
    return int(n)


if __name__ == "__main__":
    print(f"seeded {seed()} metric definitions")
