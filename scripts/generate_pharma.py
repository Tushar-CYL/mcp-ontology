"""Synthetic PHARMA dataset — large, realistic, reproducible.

Tables (with foreign keys): therapeutic_area, manufacturer, drug, active_ingredient,
drug_ingredient, physician, patient, pharmacy, clinical_trial, trial_result,
prescription, adverse_event, drug_batch, regulatory_approval.

Run: ``python -m scripts.generate_pharma --out data/raw/pharma --scale large``
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from scripts._gen_common import Gen

SCALES = {
    "small": dict(areas=8, manufacturers=20, drugs=200, ingredients=300, physicians=400,
                  patients=4_000, pharmacies=120, trials=200, prescriptions=20_000),
    "medium": dict(areas=20, manufacturers=120, drugs=4_000, ingredients=6_000, physicians=8_000,
                   patients=200_000, pharmacies=2_000, trials=3_000, prescriptions=1_500_000),
    "large": dict(areas=30, manufacturers=300, drugs=12_000, ingredients=18_000, physicians=20_000,
                  patients=600_000, pharmacies=6_000, trials=8_000, prescriptions=4_000_000),
}

COUNTRIES = ["US", "UK", "DE", "FR", "IN", "JP", "CH", "CA", "AU", "IT"]
AREAS = ["Cardiology", "Oncology", "Neurology", "Dermatology", "Endocrinology", "Immunology",
         "Psychiatry", "Respiratory", "Gastroenterology", "Infectious Disease"]
FORMS = ["Tablet", "Capsule", "Injection", "Syrup", "Cream", "Inhaler", "Patch"]
PHASES = ["Phase I", "Phase II", "Phase III", "Phase IV"]
TRIAL_OUTCOME = ["Success", "Failed", "Terminated", "Ongoing", "Inconclusive"]
SEVERITY = ["Mild", "Moderate", "Severe", "Life-threatening"]
APPROVAL_STATUS = ["Approved", "Pending", "Rejected", "Withdrawn"]
BAD = 0.012


def generate(out: Path, scale: str = "medium", seed: int = 42) -> dict:
    g = Gen(out, seed)
    cfg = SCALES[scale]
    start, end = date(2015, 1, 1), date(2026, 11, 1)

    w = g.table("therapeutic_area", ["area_id", "area_name"])
    areas = []
    for i in range(1, cfg["areas"] + 1):
        aid = g.code("TA", i, 3); areas.append(aid)
        w.write([aid, f"{g.pick(AREAS)} {i:03d}"])
    g.done(w)

    w = g.table("manufacturer", ["manufacturer_id", "manufacturer_name", "country", "approved"])
    makers = []
    for i in range(1, cfg["manufacturers"] + 1):
        mid = g.code("MFR", i, 4); makers.append(mid)
        w.write([mid, f"Manufacturer {i:04d}", g.pick(COUNTRIES),
                 "" if g.chance(BAD) else g.pick(["yes", "no"])])
    g.done(w)

    w = g.table("drug", ["drug_id", "drug_name", "area_id", "manufacturer_id", "form",
                        "strength_mg", "list_price"])
    drugs = []
    for i in range(1, cfg["drugs"] + 1):
        did = g.code("DRG", i, 7); drugs.append(did)
        w.write([did, f"Drug {i:07d}", g.pick(areas), g.pick(makers), g.pick(FORMS),
                 g.rnd.choice([5, 10, 20, 40, 50, 100, 200, 500]), g.money(2, 5000)])
    g.done(w)

    w = g.table("active_ingredient", ["ingredient_id", "ingredient_name", "inn_code"])
    ings = []
    for i in range(1, cfg["ingredients"] + 1):
        iid = g.code("ING", i, 6); ings.append(iid)
        w.write([iid, f"Ingredient {i:06d}", g.code("INN", i, 7)])
    g.done(w)

    w = g.table("drug_ingredient", ["drug_ingredient_id", "drug_id", "ingredient_id", "amount_mg"])
    di_no = 0
    for did in drugs:
        for iid in g.rnd.sample(ings, 1 + g.rnd.randrange(3)):
            di_no += 1
            w.write([g.code("DI", di_no, 9), did, iid, g.rnd.choice([5, 10, 25, 50, 100, 250])])
    g.done(w)

    w = g.table("physician", ["physician_id", "physician_name", "area_id", "country"])
    docs = []
    for i in range(1, cfg["physicians"] + 1):
        pid = g.code("DOC", i, 6); docs.append(pid)
        w.write([pid, f"Dr {i:06d}", g.pick(areas), g.pick(COUNTRIES)])
    g.done(w)

    w = g.table("patient", ["patient_id", "birth_year", "sex", "country", "enrolled_on"])
    patients = []
    for i in range(1, cfg["patients"] + 1):
        pid = g.code("PT", i, 8); patients.append(pid)
        w.write([pid, g.rnd.randint(1940, 2020), g.pick(["M", "F", "Other"]),
                 g.pick(COUNTRIES), g.day_between(start, end)])
    g.done(w)

    w = g.table("pharmacy", ["pharmacy_id", "pharmacy_name", "country", "type"])
    pharmacies = []
    for i in range(1, cfg["pharmacies"] + 1):
        pid = g.code("PH", i, 5); pharmacies.append(pid)
        w.write([pid, f"Pharmacy {i:05d}", g.pick(COUNTRIES),
                 g.pick(["Retail", "Hospital", "Online", "Specialty"])])
    g.done(w)

    w = g.table("clinical_trial", ["trial_id", "drug_id", "phase", "start_date", "end_date",
                                   "enrolled", "outcome"])
    trials = []
    for i in range(1, cfg["trials"] + 1):
        tid = g.code("CT", i, 6); trials.append(tid)
        w.write([tid, g.pick(drugs), g.pick(PHASES), g.day_between(start, end),
                 g.day_between(start, end), g.rnd.randint(20, 5000),
                 "" if g.chance(BAD) else g.pick(TRIAL_OUTCOME)])
    g.done(w)

    w = g.table("trial_result", ["result_id", "trial_id", "endpoint", "measured_value", "p_value"])
    tr_no = 0
    for tid in trials:
        for _ in range(1 + g.rnd.randrange(4)):
            tr_no += 1
            w.write([g.code("TR", tr_no, 9), tid,
                     g.pick(["Efficacy", "Safety", "Dosage", "Survival", "Response Rate"]),
                     g.money(0, 100), f"{g.rnd.uniform(0, 0.2):.4f}"])
    g.done(w)

    # prescriptions (the big table)
    w = g.table("prescription", ["prescription_id", "patient_id", "physician_id", "drug_id",
                                 "pharmacy_id", "prescribed_on", "quantity", "days_supply", "cost"])
    for i in range(1, cfg["prescriptions"] + 1):
        w.write([g.code("RX", i, 10), g.pick(patients), g.pick(docs), g.pick(drugs),
                 g.pick(pharmacies), g.day_between(start, end), g.rnd.randint(1, 180),
                 g.rnd.choice([7, 14, 30, 60, 90]), g.money(1, 2000)])
    g.done(w)

    w = g.table("adverse_event", ["event_id", "drug_id", "patient_id", "severity",
                                  "reported_on", "resolved"])
    ae_no = 0
    for i in range(1, max(1, cfg["prescriptions"] // 40) + 1):
        ae_no += 1
        w.write([g.code("AE", ae_no, 9), g.pick(drugs), g.pick(patients),
                 g.pick(SEVERITY), g.day_between(start, end), g.pick(["yes", "no"])])
    g.done(w)

    w = g.table("drug_batch", ["batch_id", "drug_id", "manufacturer_id", "manufactured_on",
                               "expiry_date", "quantity", "disposition"])
    for i in range(1, cfg["drugs"] * 3 + 1):
        w.write([g.code("BATCH", i, 8), g.pick(drugs), g.pick(makers),
                 g.day_between(start, end), g.day_between(start, end), g.rnd.randint(1000, 500000),
                 g.pick(["Released", "Quarantined", "Rejected", "Recalled"])])
    g.done(w)

    w = g.table("regulatory_approval", ["approval_id", "drug_id", "country", "status", "approved_on"])
    ap_no = 0
    for did in drugs:
        for _ in range(1 + g.rnd.randrange(3)):
            ap_no += 1
            w.write([g.code("APP", ap_no, 9), did, g.pick(COUNTRIES),
                     g.pick(APPROVAL_STATUS), g.day_between(start, end)])
    g.done(w)

    return g.counts


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate a synthetic pharma dataset.")
    ap.add_argument("--out", default="data/raw/pharma")
    ap.add_argument("--scale", choices=list(SCALES), default="medium")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    counts = generate(Path(args.out), args.scale, args.seed)
    total = sum(counts.values())
    print(f"pharma/{args.scale}: {total:,} rows across {len(counts)} tables")
    for name, n in counts.items():
        print(f"  {name:20s} {n:>12,}")


if __name__ == "__main__":
    main()
