"""Synthetic RETAIL dataset — large, realistic, reproducible.

Tables (with foreign keys): region, store, category, supplier, product,
customer, employee, promotion, sales_order, order_item, inventory, product_return.

Run: ``python -m scripts.generate_retail --out data/raw/retail --scale large``
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from scripts._gen_common import Gen

SCALES = {
    "small": dict(regions=4, stores=20, categories=12, suppliers=40, products=1_000,
                  customers=2_000, employees=200, promotions=30, orders=10_000),
    "medium": dict(regions=8, stores=120, categories=40, suppliers=400, products=40_000,
                   customers=120_000, employees=4_000, promotions=300, orders=800_000),
    "large": dict(regions=12, stores=300, categories=80, suppliers=1_200, products=120_000,
                  customers=400_000, employees=12_000, promotions=800, orders=3_000_000),
}

COUNTRIES = ["US", "UK", "DE", "FR", "IN", "JP", "BR", "CA", "AU", "MX"]
SEGMENTS = ["Electronics", "Apparel", "Home", "Grocery", "Beauty", "Sports", "Toys"]
CHANNELS = ["Online", "In-Store", "Mobile App", "Marketplace"]
ORDER_STATUS = ["Placed", "Shipped", "Delivered", "Cancelled", "Returned"]
PAY_METHODS = ["Card", "PayPal", "Bank Transfer", "Cash on Delivery", "Gift Card"]
RETURN_REASONS = ["Defective", "Wrong Item", "No Longer Needed", "Late Delivery", "Better Price"]
BAD = 0.012


def generate(out: Path, scale: str = "medium", seed: int = 42) -> dict:
    g = Gen(out, seed)
    cfg = SCALES[scale]
    start, end = date(2021, 1, 1), date(2026, 11, 1)

    w = g.table("region", ["region_id", "region_name", "country"])
    regions = []
    for i in range(1, cfg["regions"] + 1):
        rid = g.code("REG", i, 3); regions.append(rid)
        w.write([rid, f"Region {i:03d}", g.pick(COUNTRIES)])
    g.done(w)

    w = g.table("store", ["store_id", "store_name", "region_id", "store_type", "opened_on"])
    stores = []
    for i in range(1, cfg["stores"] + 1):
        sid = g.code("ST", i, 5); stores.append(sid)
        w.write([sid, f"Store {i:05d}", g.pick(regions),
                 g.pick(["Flagship", "Standard", "Outlet", "Pop-up"]), g.day_between(start, end)])
    g.done(w)

    w = g.table("category", ["category_id", "category_name", "segment"])
    cats = []
    for i in range(1, cfg["categories"] + 1):
        cid = g.code("CAT", i, 3); cats.append(cid)
        w.write([cid, f"{g.pick(SEGMENTS)} {i:03d}", g.pick(SEGMENTS)])
    g.done(w)

    w = g.table("supplier", ["supplier_id", "supplier_name", "country", "rating", "approved"])
    suppliers = []
    for i in range(1, cfg["suppliers"] + 1):
        sid = g.code("SUP", i, 5); suppliers.append(sid)
        w.write([sid, f"Supplier {i:05d}", g.pick(COUNTRIES),
                 g.rnd.randint(1, 5), "" if g.chance(BAD) else g.pick(["yes", "no"])])
    g.done(w)

    w = g.table("product", ["product_id", "product_name", "category_id", "supplier_id",
                            "unit_price", "cost", "brand"])
    products = []
    for i in range(1, cfg["products"] + 1):
        pid = g.code("P", i, 8); products.append(pid)
        price = g.rnd.uniform(2, 2000)
        w.write([pid, f"Product {i:08d}", g.pick(cats), g.pick(suppliers),
                 f"{price:.2f}", f"{price * g.rnd.uniform(0.4, 0.8):.2f}",
                 f"Brand {g.rnd.randint(1, 200):03d}"])
    g.done(w)

    w = g.table("customer", ["customer_id", "customer_name", "region_id", "segment",
                            "joined_on", "loyalty_tier"])
    customers = []
    for i in range(1, cfg["customers"] + 1):
        cid = g.code("C", i, 8); customers.append(cid)
        w.write([cid, f"Customer {i:08d}", g.pick(regions), g.pick(SEGMENTS),
                 g.day_between(start, end), g.pick(["Bronze", "Silver", "Gold", "Platinum"])])
    g.done(w)

    w = g.table("employee", ["employee_id", "employee_name", "store_id", "role", "hired_on"])
    employees = []
    for i in range(1, cfg["employees"] + 1):
        eid = g.code("E", i, 6); employees.append(eid)
        w.write([eid, f"Employee {i:06d}", g.pick(stores),
                 g.pick(["Cashier", "Manager", "Associate", "Supervisor"]), g.day_between(start, end)])
    g.done(w)

    w = g.table("promotion", ["promotion_id", "promotion_name", "discount_pct", "channel"])
    promos = []
    for i in range(1, cfg["promotions"] + 1):
        pid = g.code("PROMO", i, 4); promos.append(pid)
        w.write([pid, f"Promotion {i:04d}", g.rnd.choice([5, 10, 15, 20, 25, 30, 50]), g.pick(CHANNELS)])
    g.done(w)

    # orders + items (the big tables)
    ow = g.table("sales_order", ["order_id", "customer_id", "store_id", "employee_id",
                                 "order_date", "channel", "status", "payment_method", "total_amount"])
    iw = g.table("order_item", ["order_item_id", "order_id", "product_id", "quantity",
                                "unit_price", "line_total", "promotion_id"])
    item_no = 0
    for o in range(1, cfg["orders"] + 1):
        oid = g.code("SO", o, 9)
        status = "" if g.chance(BAD) else g.pick(ORDER_STATUS)
        n_items = 1 + g.rnd.randrange(5)
        total = 0.0
        for _ in range(n_items):
            item_no += 1
            pid = g.pick(products)
            qty = 1 + g.rnd.randrange(8)
            price = g.rnd.uniform(2, 2000)
            line = qty * price
            total += line
            iw.write([g.code("OI", item_no, 11), oid, pid, qty, f"{price:.2f}", f"{line:.2f}",
                      g.pick(promos) if g.chance(0.25) else ""])
        ow.write([oid, g.pick(customers), g.pick(stores), g.pick(employees),
                  g.day_between(start, end), g.pick(CHANNELS), status,
                  g.pick(PAY_METHODS), f"{total:.2f}"])
    g.done(ow); g.done(iw)

    w = g.table("inventory", ["inventory_id", "product_id", "store_id", "on_hand", "reorder_level"])
    inv_no = 0
    for s in stores:
        for pid in g.rnd.sample(products, min(len(products), 400)):
            inv_no += 1
            w.write([g.code("INV", inv_no, 10), pid, s, g.rnd.randint(0, 5000), g.rnd.randint(10, 200)])
    g.done(w)

    w = g.table("product_return", ["return_id", "order_item_id", "reason", "refund_amount", "returned_on"])
    ret_no = 0
    for r in range(1, max(1, item_no // 20) + 1):
        ret_no += 1
        w.write([g.code("RET", ret_no, 10), g.code("OI", g.rnd.randint(1, item_no), 11),
                 g.pick(RETURN_REASONS), g.money(1, 500), g.day_between(start, end)])
    g.done(w)

    return g.counts


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate a synthetic retail dataset.")
    ap.add_argument("--out", default="data/raw/retail")
    ap.add_argument("--scale", choices=list(SCALES), default="medium")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    counts = generate(Path(args.out), args.scale, args.seed)
    total = sum(counts.values())
    print(f"retail/{args.scale}: {total:,} rows across {len(counts)} tables")
    for name, n in counts.items():
        print(f"  {name:16s} {n:>12,}")


if __name__ == "__main__":
    main()
