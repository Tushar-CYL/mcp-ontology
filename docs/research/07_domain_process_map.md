# Domain process map (CPG / Pharma / Retail)

Clarity note for the domain → process → ontology flow. “Process” here means how
the industry **models and runs operational data** — not a search for “ontology
process.” We encode that as Process activities + Domain concepts, then remap the
data-level ontology after build.

## Shared pattern (hybrid core)

1. **Data first** — profile tables → draft things/links/meanings (NVIDIA Auto
   Ontology spirit: draft + human curation, SQL/YAML, no OWL reasoner).
2. **Industry seed** — Domain + Process value chain for the chosen repository.
3. **Customer process** — chat notes and/or uploaded SOPs override industry
   wording and attach Data things to *their* activities.

Core idea from manufacturing ontology design: keep a small stable spine, extend
per domain. Strata’s spine is the industry stage list in `knowledge/chains.py`.

---

## CPG / FMCG (personal care R&D → launch)

**Ops / data-modeling stages (base conversion)**

| Stage | What teams model | Typical tables | Process activity id |
|---|---|---|---|
| Understand | Segments, categories, shopper need | `category`, `brand` | `cpg.stage.understand` |
| Innovate | Formula, ingredients, trials | `formula`, `ingredient`, `formula_ingredient`, `trial`, `trial_result` | `cpg.stage.innovate` |
| Source | Vendors, raw materials | `supplier`, `raw_material` | `cpg.stage.source` |
| Plan | Specs, pack components | `specification`, `packaging_component` | `cpg.stage.plan` |
| Make | Plants, POs, batches, QC | `plant`, `production_order`, `batch`, `quality_check` | `cpg.stage.make` |
| Market | Claims, launch status | `claim`, `product.launch_status` | `cpg.stage.market` |
| Fulfil / Loyalty | (lighter in current seed) | product distribution | later stages on chain |

**Things the Process should `uses` / `produces`**

- Innovate **uses** Ingredient, Raw Material; **produces** Formula, Trial.
- Make **uses** Formula, Product; **produces** Batch, Quality Check.
- Market **uses** Product; **produces** Claim.

Ship seed: `chains.process_seed("cpg")` + CPG entities in `domain_seed`.
Raw data: `data/raw/cpg`.

---

## Pharma / Life Sciences

**Ops / data-modeling stages**

| Stage | What teams model | Typical tables | Process activity id |
|---|---|---|---|
| Discover | Targets, molecules | `biological_target`, `molecule`, `sponsor` | `pharma.stage.discover` |
| Develop | Protocols, sites, investigators | `protocol`, `protocol_site`, `investigator`, `site` | `pharma.stage.develop` |
| Regulatory | Labels / claims | `claim` | `pharma.stage.regulatory` |
| Make | GMP orders, batches, QC, deviations | `production_order`, `batch`, `quality_check`, `deviation` | `pharma.stage.make` |
| Supply | Clinical supply release (PO/batch) | `production_order`, `batch` | `pharma.stage.supply` |
| Access | Reimbursement dossiers | `market_access`, `product` | `pharma.stage.access` |
| Monitor | PV signals, adverse events | `safety_signal`, `adverse_event` | `pharma.stage.monitor` |

**Process ↔ Data**

- Develop **produces** Protocol; **uses** Product, Site.
- Make **produces** Batch, Deviation; **uses** Product.
- Monitor **produces** Safety Signal; **uses** Product, Adverse Event.

Ship seed: `chains.process_seed("pharma")`. Raw data: `data/raw/pharma`.

---

## Retail

**Ops / data-modeling stages**

| Stage | What teams model | Typical tables | Process activity id |
|---|---|---|---|
| Understand | Customer / market | `customer`, `banner`, `category` | `retail.stage.understand` |
| Plan | Assortment & range | `assortment`, `assortment_item` | `retail.stage.plan` |
| Source | Vendors, POs | `vendor`, `purchase_order`, `purchase_order_line` | `retail.stage.source` |
| Merchandise | Product, promo, markdown | `product`, `promotion`, `markdown` | `retail.stage.merchandise` |
| Logistics | Inventory batches | `batch`, `store` | `retail.stage.logistics` |
| Store / Digital | Sales orders | `sales_order`, `sales_order_line` | `retail.stage.store` / `digital` |
| Loyalty | Returns, loyalty | `return`, `loyalty_event` | `retail.stage.loyalty` |

**Process ↔ Data**

- Plan **produces** Assortment; **uses** Product, Category.
- Source **produces** Purchase Order; **uses** Vendor.
- Merchandise **produces** Promotion, Markdown; **uses** Product.
- Loyalty **produces** Return, Loyalty Event; **uses** Customer.

Ship seed: `chains.process_seed("retail")`. Raw data: `data/raw/retail`.

---

## Precedence (after data build)

1. Person edit (`by=you`) — never overwritten.
2. Customer process / glossary — company wording.
3. Industry standard (repository / chain).
4. AI / engine draft.

## Connect UX implication

Pick industry → show editable Process spine → optional chat notes + file upload →
Build data ontology → seed Domain/Process → apply customer process → remap
things onto activities.