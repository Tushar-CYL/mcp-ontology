# Data generator

Generate realistic, related data for **any** domain, from a few hundred rows to
tens of millions. Standalone: only Python and `duckdb` are needed, and it imports
nothing else from Strata.

```
python data_generator/generate_data.py
```

It asks you:

1. **Which industry or domain** — anything (pharma, retail banking, airline
   operations, logistics, insurance, ...), not a fixed list.
2. **How detailed** — Compact (6 tables) to Industry model (30 tables).
3. **How much data** — Tiny demo (1k) to Industry level (50M rows in the largest
   table); or pass your own number with `--rows`.
4. **What format** — CSV, Parquet, DuckDB or SQLite.
5. **Where** to put it.

Your AI model (the `EYQ_*` settings in `.env`) designs the tables and columns for
the domain; this program then writes the rows. With no AI configured, or if the
AI call fails, it falls back to a built-in general business design.

## What you get

A folder named after the domain, with a sub-folder per group and one file per
table, plus `_blueprint.json` (the design) and `README.txt`:

```
data/airline_operations/
  Master data/   aircraft.csv  flight_schedule.csv
  Reference/     airport.csv
  Transactions/  flight_leg.csv  booking.csv  turnaround_service_event.csv
  _blueprint.json  README.txt
```

The data is realistic and consistent:

- every **foreign key** points at a real row (no dangling references);
- **values follow rules** — amounts in range and right-skewed, categories with
  realistic weights, codes matching a pattern, names/emails/phones;
- **related columns** — a time can come after another (`actual_departure` after
  `scheduled_departure`), and a category can depend on another (an aircraft's
  `model` matches its `manufacturer`);
- **derived totals** — `line_total = quantity * unit_price`;
- the **same seed** always produces the same bytes.

## Run it without questions

```
python data_generator/generate_data.py \
  --domain "retail banking" --detail standard --scale large \
  --format parquet --out data --yes
```

Other flags: `--rows N` (exact size), `--no-ai` (built-in design), `--seed N`,
`--blueprint path/to/_blueprint.json` (reuse a saved design), `--model NAME`.

## Use it in Strata

Ontology → New ontology → give the generated folder as the data.
