"""Give every governed metric an executable ``base_sql``.

The metrics were seeded with a prose ``value_expr`` ("the sum of Target Value
(Product Specification, column target_value)") and a null ``base_sql``, so only
the count metrics ever ran. This derives real SQL over the published
``semantic.v_*`` views:

* count metrics      -> ``SELECT count(*)::bigint AS value FROM v``
* sum / average      -> ``SELECT {agg}("col")::numeric AS value FROM v``   (view found by column)
* rejected batches   -> a filtered count.

Idempotent. Run: ``python -m backend.scripts.fix_metrics``.
"""

from __future__ import annotations

import re

from backend.app.db.engine import connect

# count metrics -> their view
COUNT_VIEW = {
    "product_count": "v_product", "brand_count": "v_brand", "ingredient_count": "v_ingredient",
    "supplier_count": "v_supplier", "trial_count": "v_trial", "trial_result_count": "v_trial_result",
    "quality_check_count": "v_quality_check", "product_formula_count": "v_formula",
    "production_order_count": "v_production_order", "production_batch_count": "v_batch",
    "product_specification_count": "v_specification", "product_claim_count": "v_claim",
    "product_category_count": "v_category", "raw_material_count": "v_raw_material",
    "packaging_component_count": "v_packaging_component", "manufacturing_plant_count": "v_plant",
}


_NUMERIC = {"integer", "bigint", "smallint", "numeric", "double precision", "real", "decimal"}


def _view_columns(con) -> dict[str, dict[str, str]]:
    """``{view: {column: data_type}}`` for every semantic view."""
    rows = con.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'semantic' AND table_name LIKE 'v\\_%' ESCAPE '\\'"
    ).fetchall()
    out: dict[str, dict[str, str]] = {}
    for r in rows:
        out.setdefault(r["table_name"], {})[r["column_name"]] = r["data_type"]
    return out


def _view_for_column(cols: dict[str, dict[str, str]], column: str) -> tuple[str, str] | None:
    for view, cset in cols.items():
        if column in cset:
            return f"semantic.{view}", cset[column]
    return None


def _numeric_expr(agg: str, column: str, data_type: str) -> str:
    """A safe aggregate: text columns are coerced to numeric where they look it."""
    if data_type in _NUMERIC:
        return f'{agg}("{column}")'
    # text/varchar: aggregate only the values that parse as a number
    guard = (f"CASE WHEN \"{column}\" ~ '^-?[0-9]+(\\.[0-9]+)?$' "
             f"THEN \"{column}\"::numeric END")
    return f"{agg}({guard})"


def repair() -> dict:
    fixed = 0
    details = []
    with connect() as con:
        cols = _view_columns(con)
        metrics = con.execute(
            "SELECT name, value_expr FROM semantic.metric_definition"
        ).fetchall()
        for m in metrics:
            name = m["name"]
            expr = (m["value_expr"] or "").lower()
            base = None

            if name == "rejected_production_batches":
                disp = next((c for c in cols.get("v_batch", {})
                             if c in ("disposition", "batch_disposition", "status")), None)
                if disp:
                    base = (f"SELECT count(*)::bigint AS value FROM semantic.v_batch "
                            f"WHERE lower({disp}) LIKE '%reject%'")
            elif name in COUNT_VIEW:
                base = f"SELECT count(*)::bigint AS value FROM semantic.{COUNT_VIEW[name]}"
            else:
                agg = "sum" if "sum of" in expr or expr.startswith("the sum") else (
                    "avg" if "average of" in expr or "avg" in expr else None)
                col = re.search(r"column\s+(\w+)", expr)
                found = _view_for_column(cols, col.group(1)) if col else None
                if agg and found:
                    view, dtype = found
                    base = (f'SELECT {_numeric_expr(agg, col.group(1), dtype)}::numeric '
                            f'AS value FROM {view}')

            if base:
                con.execute(
                    "UPDATE semantic.metric_definition SET base_sql = %s WHERE name = %s",
                    [base, name])
                fixed += 1
            else:
                details.append(name)
        con.commit()
    return {"fixed": fixed, "unresolved": details}


if __name__ == "__main__":
    print(repair())
