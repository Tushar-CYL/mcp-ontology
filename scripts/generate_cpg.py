"""Generate a large, connected CPG (personal-care) dataset as CSV tables.

This is the Phase-1 foundation for the CPG ontology/knowledge-graph work: a
realistic Consumer Packaged Goods dataset centred on R&D / Formulation and the
surrounding Product, Sourcing and Manufacturing slice. It is written as a folder
of CSV files under ``data/raw/cpg`` so it connects exactly like any other source
(the same way the olist dataset does).

Design goals
------------
* **Connected**: 17 tables joined by foreign keys, so the ontology and the
  knowledge graph have rich, real relationships to show.
* **Realistic**: generic, non-branded personal-care terminology (ingredients,
  functions, pack sizes, trial metrics). No real company or brand names.
* **Large**: a few million rows at the default ``medium`` scale, enough to be
  confident the tooling holds up; configurable with ``--scale``.
* **Deterministic**: a fixed seed, so the same scale always produces the same
  data and the tests can assert on it.
* **Honest flaws**: a small, controlled share of data-quality problems (orphan
  links, out-of-range values, missing codes, duplicate names) so the review,
  proof and trust features have genuine issues to surface.

Usage
-----
    python scripts/generate_cpg.py                # medium, -> data/raw/cpg
    python scripts/generate_cpg.py --scale large
    python scripts/generate_cpg.py --scale small --out /tmp/cpg_small
"""

from __future__ import annotations

import argparse
import csv
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

# --------------------------------------------------------------------------- #
# Reference vocabulary (generic, factual personal-care terms; no brands).
# --------------------------------------------------------------------------- #
SEGMENTS = ["Hair Care", "Skin Care", "Oral Care", "Body Care", "Hand & Sanitiser",
            "Deodorant", "Sun Care", "Baby Care"]
CATEGORY_WORDS = ["Shampoo", "Conditioner", "Body Wash", "Hand Wash", "Face Cream",
                  "Body Lotion", "Toothpaste", "Mouthwash", "Deodorant Stick",
                  "Sunscreen Lotion", "Lip Balm", "Face Serum", "Hair Oil",
                  "Micellar Water", "Shower Gel", "Bar Soap", "Hair Mask",
                  "Night Cream", "Sheet Mask", "Cleansing Gel"]
INGREDIENT_BASES = [
    "Glycerin", "Sodium Lauryl Sulfate", "Cocamidopropyl Betaine", "Citric Acid",
    "Sodium Chloride", "Phenoxyethanol", "Panthenol", "Niacinamide", "Hyaluronic Acid",
    "Shea Butter", "Coconut Oil", "Aloe Vera Extract", "Tocopherol", "Dimethicone",
    "Cetearyl Alcohol", "Stearic Acid", "Titanium Dioxide", "Zinc Oxide", "Menthol",
    "Sodium Fluoride", "Xanthan Gum", "Carbomer", "Propylene Glycol", "Salicylic Acid",
    "Lactic Acid", "Argan Oil", "Jojoba Oil", "Green Tea Extract", "Caffeine",
    "Retinol", "Allantoin", "Sodium Benzoate", "Potassium Sorbate", "Fragrance",
]
INGREDIENT_FUNCTIONS = ["Surfactant", "Emollient", "Humectant", "Preservative",
                        "Fragrance", "Thickener", "pH Adjuster", "Colourant",
                        "Active", "Solvent", "Emulsifier", "UV Filter", "Conditioning Agent"]
MATERIAL_TYPES = ["Chemical", "Botanical Extract", "Mineral", "Polymer",
                  "Fragrance Compound", "Natural Oil"]
HAZARD_CLASSES = ["None", "Irritant", "Flammable", "Corrosive", "Environmental"]
UNITS = ["kg", "L", "g", "mL"]
COUNTRIES = ["IN", "GB", "US", "DE", "FR", "BR", "CN", "JP", "MX", "PL", "ID", "ZA"]
RISK_RATINGS = ["Low", "Medium", "High"]
FORMULA_STATUS = ["Draft", "In Trial", "Approved", "Scaled Up", "Retired"]
LAUNCH_STATUS = ["Concept", "In Development", "Launched", "Discontinued"]
TRIAL_TYPES = ["Stability", "Efficacy", "Sensory", "Compatibility", "Microbiology",
               "Pilot Scale-up"]
TRIAL_OUTCOMES = ["Pass", "Fail", "Conditional", "Pending"]
TRIAL_METRICS = ["Viscosity", "pH", "Foam Height", "Moisturisation Index",
                 "Cleansing Efficacy", "Colour dE", "Odour Score", "Preservative Efficacy"]
SPEC_TYPES = ["pH Range", "Viscosity", "Fill Weight", "Microbial Limit",
              "Colour", "Fragrance Load", "Active Concentration"]
PACK_COMPONENTS = ["Bottle", "Cap", "Pump", "Label", "Carton", "Tube", "Jar", "Sachet"]
PACK_MATERIALS = ["PET", "HDPE", "PP", "Glass", "Aluminium", "Paperboard", "PCR PET"]
CLAIM_TYPES = ["Marketing", "Regulatory", "Sustainability", "Dermatological"]
CLAIM_TEXTS = ["Paraben free", "Dermatologically tested", "Suitable for sensitive skin",
               "98% natural origin", "Vegan formula", "Recyclable packaging",
               "No added sulphates", "pH balanced", "Cruelty free", "Clinically proven"]
PLANT_CITIES = ["Mumbai", "Manchester", "Cincinnati", "Hamburg", "Lyon",
                "Sao Paulo", "Guangzhou", "Osaka", "Monterrey", "Poznan"]


@dataclass(frozen=True)
class Scale:
    """How many rows per table. Only the base counts are set here; bridge and
    child tables are sized relative to their parents while generating."""
    brands: int
    categories: int
    suppliers: int
    raw_materials: int
    ingredients: int
    products: int
    plants: int


SCALES = {
    "small": Scale(6, 8, 40, 120, 90, 300, 4),
    "medium": Scale(40, 25, 2_000, 8_000, 6_000, 20_000, 30),
    "large": Scale(80, 40, 6_000, 25_000, 18_000, 80_000, 60),
}

BAD = 0.012  # share of rows that carry a deliberate data-quality problem


def _sku(n: int) -> str: return f"SKU-{n:08d}"
def _code(prefix: str, n: int, width: int = 6) -> str: return f"{prefix}-{n:0{width}d}"


class Writer:
    """A tiny CSV sink: open, write header, stream rows, report the count."""

    def __init__(self, folder: Path, name: str, header: list[str]):
        self.path = folder / f"{name}.csv"
        self._fh = self.path.open("w", newline="", encoding="utf-8")
        self._w = csv.writer(self._fh)
        self._w.writerow(header)
        self.name = name
        self.rows = 0

    def write(self, row: list) -> None:
        self._w.writerow(row)
        self.rows += 1

    def close(self) -> None:
        self._fh.close()


def generate(out: Path, scale: str = "medium", seed: int = 42, bad: float | None = None) -> dict[str, int]:
    """Write every CSV table under ``out`` and return the row count per table."""
    bad_rate = BAD if bad is None else float(bad)
    cfg = SCALES[scale]
    rnd = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    def pick(seq): return seq[rnd.randrange(len(seq))]
    def chance(p: float) -> bool: return rnd.random() < p
    def day_between(a: date, b: date) -> str:
        return (a + timedelta(days=rnd.randrange((b - a).days))).isoformat()

    start, end = date(2021, 1, 1), date(2026, 11, 1)

    # ---- brand ----------------------------------------------------------- #
    w = Writer(out, "brand", ["brand_id", "brand_name", "business_unit"])
    for i in range(1, cfg.brands + 1):
        w.write([_code("BR", i, 3), f"Brand {i:03d}", pick(SEGMENTS)])
    counts[w.name] = w.rows; w.close()

    # ---- category -------------------------------------------------------- #
    w = Writer(out, "category", ["category_id", "category_name", "segment"])
    cats = []
    for i in range(1, cfg.categories + 1):
        name = f"{pick(CATEGORY_WORDS)}"
        cats.append(_code("CAT", i, 3))
        w.write([cats[-1], name, pick(SEGMENTS)])
    counts[w.name] = w.rows; w.close()

    # ---- supplier -------------------------------------------------------- #
    w = Writer(out, "supplier", ["supplier_id", "supplier_name", "country",
                                 "risk_rating", "approved"])
    suppliers = []
    for i in range(1, cfg.suppliers + 1):
        sid = _code("SUP", i, 5); suppliers.append(sid)
        risk = "Unknown" if chance(bad_rate) else pick(RISK_RATINGS)   # bad: invalid rating
        w.write([sid, f"Supplier {i:05d}", pick(COUNTRIES), risk,
                 "Y" if chance(0.85) else "N"])
    counts[w.name] = w.rows; w.close()

    # ---- raw_material ---------------------------------------------------- #
    w = Writer(out, "raw_material", ["material_id", "material_name", "material_type",
                                     "supplier_id", "unit_of_measure", "hazard_class"])
    materials = []
    for i in range(1, cfg.raw_materials + 1):
        mid = _code("MAT", i, 6); materials.append(mid)
        base = pick(INGREDIENT_BASES)
        sup = suppliers[rnd.randrange(len(suppliers))]
        w.write([mid, f"{base} ({pick(MATERIAL_TYPES)})", pick(MATERIAL_TYPES),
                 sup, pick(UNITS), pick(HAZARD_CLASSES)])
    counts[w.name] = w.rows; w.close()

    # ---- ingredient ------------------------------------------------------ #
    w = Writer(out, "ingredient", ["ingredient_id", "ingredient_name", "inci_name",
                                   "material_id", "function"])
    ingredients = []
    dup_name = None
    for i in range(1, cfg.ingredients + 1):
        iid = _code("ING", i, 6); ingredients.append(iid)
        base = pick(INGREDIENT_BASES)
        name = base
        if dup_name and chance(bad_rate):                 # bad: same name, different id
            name = dup_name
        elif chance(0.02):
            dup_name = base
        mat = materials[rnd.randrange(len(materials))]
        w.write([iid, name, base.upper(), mat, pick(INGREDIENT_FUNCTIONS)])
    counts[w.name] = w.rows; w.close()

    # ---- product --------------------------------------------------------- #
    w = Writer(out, "product", ["product_id", "product_name", "brand_id",
                                "category_id", "pack_size_ml", "gtin",
                                "launch_status", "net_weight_g"])
    products = []
    for i in range(1, cfg.products + 1):
        pid = _sku(i); products.append(pid)
        brand = f"BR-{rnd.randrange(1, cfg.brands + 1):03d}"
        cat = cats[rnd.randrange(len(cats))]
        size = pick([30, 50, 75, 100, 150, 200, 250, 400, 500, 1000])
        # A guaranteed handful of each flaw (deterministic, so the review/proof
        # features always have something to show), plus a probabilistic tail.
        gtin = "" if (3 <= i <= 7 or chance(bad_rate)) else f"{rnd.randrange(10**12, 10**13)}"
        status = "" if (8 <= i <= 12 or chance(bad_rate)) else pick(LAUNCH_STATUS)
        w.write([pid, f"{pick(CATEGORY_WORDS)} {size}ml {i:06d}", brand, cat,
                 size, gtin, status, round(size * rnd.uniform(0.9, 1.1), 1)])
    counts[w.name] = w.rows; w.close()

    # ---- formula (some products have several versions) ------------------- #
    w = Writer(out, "formula", ["formula_id", "formula_code", "product_id",
                                "version", "status", "created_at"])
    formulas: list[tuple[str, str]] = []      # (formula_id, product_id)
    fid = 0
    for pid in products:
        for v in range(1, rnd.choices([1, 2, 3], weights=[60, 30, 10])[0] + 1):
            fid += 1
            f = _code("FORM", fid, 7)
            formulas.append((f, pid))
            w.write([f, f"F{fid:07d}-v{v}", pid, v, pick(FORMULA_STATUS),
                     day_between(start, end)])
    counts[w.name] = w.rows; w.close()

    # ---- formula_ingredient (the big bridge) ----------------------------- #
    w = Writer(out, "formula_ingredient", ["formula_id", "ingredient_id",
                                           "percentage", "phase"])
    for f, _pid in formulas:
        n = rnd.randrange(6, 18)
        used = set()
        for _ in range(n):
            ing = ingredients[rnd.randrange(len(ingredients))]
            if ing in used:
                continue
            used.add(ing)
            if chance(bad_rate / 2):
                ing = "ING-999999"                     # bad: orphan ingredient
            pct = round(rnd.uniform(0.01, 40), 2)
            if chance(bad_rate):
                pct = -pct                             # bad: negative percentage
            w.write([f, ing, pct, pick(["A", "B", "C", "Water", "Oil"])])
    counts[w.name] = w.rows; w.close()

    # ---- specification --------------------------------------------------- #
    w = Writer(out, "specification", ["spec_id", "product_id", "spec_type",
                                      "target_value", "unit", "approved"])
    sid = 0
    for pid in products:
        for _ in range(rnd.randrange(1, 5)):
            sid += 1
            w.write([_code("SPEC", sid, 7), pid, pick(SPEC_TYPES),
                     round(rnd.uniform(1, 100), 2), pick(["pH", "cP", "g", "cfu/g", "%"]),
                     "Y" if chance(0.8) else "N"])
    counts[w.name] = w.rows; w.close()

    # ---- trial + trial_result ------------------------------------------- #
    wt = Writer(out, "trial", ["trial_id", "formula_id", "trial_type",
                               "trial_date", "outcome"])
    wr = Writer(out, "trial_result", ["result_id", "trial_id", "metric",
                                      "measured_value", "unit", "pass_fail"])
    tid = rid = 0
    for f, _pid in formulas:
        for _ in range(rnd.choices([0, 1, 2, 3], weights=[20, 40, 30, 10])[0]):
            tid += 1
            t = _code("TRIAL", tid, 7)
            wt.write([t, f, pick(TRIAL_TYPES), day_between(start, end), pick(TRIAL_OUTCOMES)])
            for _ in range(rnd.randrange(1, 6)):
                rid += 1
                wr.write([_code("RES", rid, 8), t, pick(TRIAL_METRICS),
                          round(rnd.uniform(0, 1000), 2), pick(["cP", "pH", "mm", "%", "dE"]),
                          "Pass" if chance(0.75) else "Fail"])
    counts[wt.name] = wt.rows; wt.close()
    counts[wr.name] = wr.rows; wr.close()

    # ---- packaging_component -------------------------------------------- #
    w = Writer(out, "packaging_component", ["pack_id", "product_id",
                                            "component_type", "material", "recyclable"])
    pid_n = 0
    for pid in products:
        for _ in range(rnd.randrange(1, 4)):
            pid_n += 1
            w.write([_code("PKG", pid_n, 7), pid, pick(PACK_COMPONENTS),
                     pick(PACK_MATERIALS), "Y" if chance(0.7) else "N"])
    counts[w.name] = w.rows; w.close()

    # ---- plant ----------------------------------------------------------- #
    w = Writer(out, "plant", ["plant_id", "plant_name", "country"])
    plants = []
    for i in range(1, cfg.plants + 1):
        pl = _code("PLANT", i, 3); plants.append(pl)
        w.write([pl, f"{pick(PLANT_CITIES)} Plant {i:03d}", pick(COUNTRIES)])
    counts[w.name] = w.rows; w.close()

    # ---- production_order + batch + quality_check ----------------------- #
    wpo = Writer(out, "production_order", ["production_order_id", "product_id",
                                           "plant_id", "quantity", "order_date", "status"])
    wb = Writer(out, "batch", ["batch_id", "production_order_id", "formula_id",
                               "manufacture_date", "quantity_kg", "disposition"])
    wq = Writer(out, "quality_check", ["qc_id", "batch_id", "check_type", "result",
                                       "measured_value", "spec_min", "spec_max"])
    formulas_by_product: dict[str, list[str]] = {}
    for f, pid in formulas:
        formulas_by_product.setdefault(pid, []).append(f)
    po_n = b_n = q_n = 0
    for pid in products:
        for _ in range(rnd.choices([0, 1, 2, 3, 5], weights=[25, 35, 20, 15, 5])[0]):
            po_n += 1
            po = _code("PO", po_n, 8)
            wpo.write([po, pid, plants[rnd.randrange(len(plants))],
                       rnd.randrange(500, 50000), day_between(start, end),
                       pick(["Planned", "Released", "Completed", "Cancelled"])])
            fs = formulas_by_product.get(pid) or [formulas[0][0]]
            for _ in range(rnd.randrange(1, 4)):
                b_n += 1
                bt = _code("BATCH", b_n, 8)
                wb.write([bt, po, fs[rnd.randrange(len(fs))], day_between(start, end),
                          round(rnd.uniform(100, 20000), 1),
                          pick(["Released", "On Hold", "Rejected", "Reworked"])])
                for _ in range(rnd.randrange(1, 4)):
                    q_n += 1
                    lo, hi = round(rnd.uniform(1, 40), 1), round(rnd.uniform(60, 100), 1)
                    val = round(rnd.uniform(0, 110), 1)
                    wq.write([_code("QC", q_n, 9), bt, pick(SPEC_TYPES),
                              "Pass" if lo <= val <= hi else "Fail", val, lo, hi])
    counts[wpo.name] = wpo.rows; wpo.close()
    counts[wb.name] = wb.rows; wb.close()
    counts[wq.name] = wq.rows; wq.close()

    # ---- claim ----------------------------------------------------------- #
    w = Writer(out, "claim", ["claim_id", "product_id", "claim_text", "claim_type",
                              "approved"])
    cid = 0
    for pid in products:
        for _ in range(rnd.choices([0, 1, 2], weights=[40, 45, 15])[0]):
            cid += 1
            w.write([_code("CLM", cid, 7), pid, pick(CLAIM_TEXTS), pick(CLAIM_TYPES),
                     "Y" if chance(0.75) else "N"])
    counts[w.name] = w.rows; w.close()

    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate a CPG personal-care dataset as CSVs.")
    ap.add_argument("--scale", choices=list(SCALES), default="medium")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--bad", type=float, default=None,
                    help="Share of deliberate data-quality problems (default 0.012).")
    ap.add_argument("--out", default="data/raw/cpg", help="Output folder for the CSVs.")
    args = ap.parse_args()
    out = Path(args.out)
    print(f"Generating CPG dataset (scale={args.scale}, seed={args.seed}, bad={args.bad}) -> {out}")
    counts = generate(out, args.scale, args.seed, bad=args.bad)
    total = sum(counts.values())
    width = max(len(n) for n in counts)
    for name, n in counts.items():
        print(f"  {name.ljust(width)}  {n:>12,}")
    print(f"  {'TOTAL'.ljust(width)}  {total:>12,} rows across {len(counts)} tables")


if __name__ == "__main__":
    main()
