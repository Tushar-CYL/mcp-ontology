"""Copy CPG CSV tables into analytics.* and check row counts.

Usage (from repo root):
    python -m backend.scripts.load_analytics
"""

from __future__ import annotations

from pathlib import Path

from backend.app.db.engine import connect

ROOT = Path(__file__).resolve().parents[2]
CSV_DIR = ROOT / "data" / "raw" / "cpg"

# csv file -> analytics table
TABLES = {
    "brand.csv": "brand",
    "category.csv": "category",
    "plant.csv": "plant",
    "supplier.csv": "supplier",
    "product.csv": "product",
    "raw_material.csv": "raw_material",
    "ingredient.csv": "ingredient",
    "formula.csv": "formula",
    "formula_ingredient.csv": "formula_ingredient",
    "packaging_component.csv": "packaging_component",
    "specification.csv": "specification",
    "claim.csv": "claim",
    "production_order.csv": "production_order",
    "batch.csv": "batch",
    "quality_check.csv": "quality_check",
    "trial.csv": "trial",
    "trial_result.csv": "trial_result",
}


def _csv_rows(path: Path) -> int:
    with path.open(newline="", encoding="utf-8") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def load() -> dict[str, int]:
    counts: dict[str, int] = {}
    with connect() as con:
        for filename, table in TABLES.items():
            path = CSV_DIR / filename
            if not path.exists():
                raise FileNotFoundError(path)
            expected = _csv_rows(path)
            copy = (
                f"COPY analytics.{table} FROM STDIN WITH "
                "(FORMAT csv, HEADER true)"
            )
            with con.cursor() as cur:
                cur.execute(f"TRUNCATE analytics.{table}")
                with path.open("rb") as handle, cur.copy(copy) as writer:
                    writer.write(handle.read())
            got = con.execute(f"SELECT count(*) AS n FROM analytics.{table}").fetchone()["n"]
            if int(got) != expected:
                raise RuntimeError(f"{table}: postgres {got} != csv {expected}")
            counts[table] = int(got)
            print(f"{table}: {got}")
        con.commit()
    return counts


if __name__ == "__main__":
    load()
