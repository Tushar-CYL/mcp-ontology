"""Generate separate CPG datasets for harder end-to-end testing.

Writes two independent folders so Connect / Ontology / KG / Chat can be exercised
against different data shapes without sharing tables:

* ``data/raw/cpg_hard_a`` — small, higher defect rate (orphans / bad ratings)
* ``data/raw/cpg_hard_b`` — small, different seed, different defect mix

Usage:
    python scripts/generate_cpg_suite.py
"""

from __future__ import annotations

import json
from pathlib import Path

from generate_cpg import generate

ROOT = Path(__file__).resolve().parents[1] / "data" / "raw"

SUITES = (
    {"name": "cpg_hard_a", "scale": "small", "seed": 101, "bad": 0.08},
    {"name": "cpg_hard_b", "scale": "small", "seed": 202, "bad": 0.05},
)


def main() -> None:
    summary = {}
    for spec in SUITES:
        out = ROOT / spec["name"]
        print(f"\n=== {spec['name']} (seed={spec['seed']}, bad={spec['bad']}) ===")
        counts = generate(out, scale=spec["scale"], seed=spec["seed"], bad=spec["bad"])
        total = sum(counts.values())
        summary[spec["name"]] = {"path": str(out), "tables": len(counts), "rows": total, **spec}
        print(f"  {len(counts)} tables · {total:,} rows -> {out}")
    meta = ROOT / "cpg_hard_suite.json"
    meta.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nWrote suite manifest {meta}")


if __name__ == "__main__":
    main()
