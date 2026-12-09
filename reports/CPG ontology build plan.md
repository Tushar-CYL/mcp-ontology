# CPG Ontology & Knowledge Graph — Build Plan

*Scope: CPG / FMCG, pilot = Personal Care → Innovation, R&D & Product Development → Formulation Development. Extensible to other CPG functions through the same architecture. Ontology + Knowledge Graph only (no Semantic/Context layer in this scope).*

---

## 1. The idea in one line
Instead of "connect your data and AI guesses an ontology", the platform combines **three knowledge layers** — the **Data** in front of us, the reusable **Process** knowledge, and the reusable **Domain** knowledge — and is honest about where every concept came from. **AI proposes · evidence supports · a person approves · the platform versions and publishes.**

---

## 2. The three ontology layers (the manager's core ask)

**Three distinct but connected repositories — not three names for one ontology.** Each has its own model, storage and lifecycle; they are linked by explicit relationships.

| # | Layer | What it holds | Source | Who can change it |
|---|---|---|---|---|
| 1 | **Data ontology** *(dynamic)* | Real tables, columns, keys, relationships, profiling | The connected **data** | Rebuilt from data; a person can correct meanings |
| 2 | **Process ontology** *(embedded + editable)* | Business **activities and their flow** (Concept → Formulation → Lab Trial → Stability → Approval → Pilot Batch → Launch); inputs/outputs, dependencies, owner | **Embedded** CPG R&D process knowledge | Team can add, edit, approve |
| 3 | **Domain ontology** *(embedded + editable)* | Business **concepts and meanings** (Product, Formula, Ingredient, Supplier…) and how they relate | **Embedded** CPG domain knowledge | Team can add, edit, approve |

**Main principle:** the **Data** layer comes from the customer's data; **Process** and **Domain** are reusable embedded knowledge we ship and the team maintains. All three are connected.

**How they link (distinct but integrated):**
`Process` step *produces/uses* a `Domain` concept, which *maps to* a `Data` table.
Example: **Lab Trial** → produces → **Trial Result** → maps to → `trial_result` table.

**Architectural principle, stated up front — Data ontology ≠ Knowledge graph:**

| Data ontology (schema level) | Knowledge graph (record level) |
|---|---|
| `product_id` is a foreign key in the formulation table | *this* product record is connected to *this* formulation record |
| tables, columns, metadata, profiling | nodes, edges, traversal over real rows |

A schema-level relationship is **not** shown as a confirmed record-level relationship unless the data supports it.

---

## 3. Concept model: layer, sources and status (separate fields)

A concept can come from **more than one source** at once, so we do **not** store a single provenance tag. Each concept carries:

| Field | Meaning | Example |
|---|---|---|
| `ontology_layer` | DATA / PROCESS / DOMAIN | DOMAIN |
| `provenance` | **one or more** sources (a list) | [PLATFORM_REFERENCE, CUSTOMER_PROVIDED, TECHNICAL_SCHEMA] |
| `created_by` / `updated_by` | user or system identity | Platform team / a business user |
| `approval_status` | Draft / In Review / Approved / Published | Approved |
| `version` | controlled version | 1.2 |

**Provenance categories** (↔ our internal labels): `PLATFORM_REFERENCE` (`standard`), `CUSTOMER_PROVIDED` (`customer`), `TECHNICAL_SCHEMA` (`engine`/`metadata`), `AI_INFERRED` (`ai`), plus a human edit (`you`).

**Conflicts are resolved, not auto-overwritten.** When two sources define a term differently (e.g. the customer's meaning vs the industry standard), **both are shown with their evidence and a person decides** — resolution is by **scope + evidence + approval**, not a fixed priority. An approved business definition is **never silently replaced** by an AI suggestion. (The earlier "you > customer > standard > ai > engine" order is only a *default hint* for an unreviewed concept, not an automatic rule.)

---

## 4. What already exists (reuse, don't rebuild)

| Capability | State |
|---|---|
| CPG synthetic data generator (3.48M rows, 17 tables, scales, flaws, FK integrity) | ✅ `scripts/generate_cpg.py` |
| Data-ontology build from schema + profiling + AI, checked against data | ✅ `ontology/simple.py`, `meaning.py` |
| Domain repository (17 CPG concepts: term, synonyms, definition, relationships, owner, status, version) | ✅ `knowledge/repository.py` (read-only) |
| Customer glossary (text parse → store → override) | ✅ `knowledge/customer.py` |
| Build merges standard + customer + data, with provenance | ✅ |
| Industry-model alignment / fit % | ✅ `knowledge/alignment.py` |
| Knowledge graph over real records (globes, record cards, traversal, multi-hop) | ✅ `knowledge_graph/` |
| Review queue, versioning, audit | ✅ `ontology/review.py`, registry |
| UI: domain picker, glossary box, provenance chip, knowledge-foundation panel | ✅ |

---

## 5. The phased build plan

Each phase: **clean modular code · validation · error handling · logging · docstrings · automated tests · a short completion report.** Run tests and fix failures before moving on. Don't break existing tests. No mock data to fake a feature.

### Phase 0 — Audit (close out)
- **Do:** write the short architecture + gap doc (what exists, what each module does, what's reused).
- **Deliverable:** `reports/architecture audit.md`.
- **Status:** mostly done in practice; needs the written doc.

### Phase 1 — CPG data generator *(DONE — finish the docs)*
- **Add:** a **data dictionary**, **relationship doc**, a **validation report** file, and a separate **corrupted** dataset mode (keep the clean default clean).
- **Tests:** already green; add the validation-report check.

### Phase 2 — Domain & Process repositories *(finish Domain, add Process)* — ✅ DONE (see `reports/Phase 2 - domain and process repositories.md`)
*Built: `knowledge/store.py` (governed engine), `knowledge/domain.py`, `knowledge/process.py` + process seed, `api/knowledge_routes.py`; 36 tests green. Governance fields as separate columns, Draft→In Review→Approved→Published lifecycle, provenance list, typed/directional/confidence relationships, process branching/loops, idempotent seeding that keeps team edits.*
- **Domain:** turn the read-only repository into a **governed service** — create / read / update / search / filter / version / **approve & publish**; keep platform vs customer separate; add the concept fields from §3 (`ontology_layer`, `provenance` list, `created_by`/`updated_by`, `approval_status`, `version`, `confidence`).
- **Process (NEW):** a parallel repository of **activities** — id, name, definition, stage, inputs, outputs, owner, domain/subdomain, source, status, version. Relationships must support **branching and loops**, not a fixed sequence: `precedes`, `produces`, `uses`, **`depends_on`, `branches_to`, `repeats_to`** (e.g. a failed Stability Test → *repeats_to* → Formulation). Seed the **R&D / Formulation** process.
- **Typed, directional relationships with confidence** (both repos): each relationship carries a **type** (e.g. contains / produces / supplied_by / parent–child) **and a direction and a confidence**, not just a cardinality.
- **Basic review brought forward:** a minimal **Draft → In Review → Approved** step now (full review/diff/publish comes in Phase 5), so generated concepts and conflicts have somewhere to go immediately.
- **Storage:** structured + versioned (registry-backed, migration-safe); not a flat prompt file.
- **API:** CRUD + approval for both; list/filter by Industry→Domain→Function→Subdomain.
- **Deliverables:** `knowledge/domain.py` (evolve `repository.py`), `knowledge/process.py`, seed data, API, tests, docs.

### Phase 3 — Domain-aware, 3-layer generation — ✅ DONE (see `reports/Phase 3 - domain-aware 3-layer generation.md`)
*Built: `knowledge/retrieve.py` (scope tree + trusted, data-narrowed retrieval), `knowledge/assemble.py` (3-layer tagging, 6 match classifications, structural validation), API `/api/knowledge/scopes` + `/api/onto/{oid}/generate`; 16 tests green. Each concept tagged with layer, provenance list, approval status, typed/directional/confidence relationships and technical mapping; proposal-only (writes nothing).*
- **Scope selector:** Industry → Domain → Function → Subdomain (over the 19 CPG domains; pilot = R&D/Formulation).
- **Retrieve** only the relevant Domain + Process knowledge for the scope (no blind full-repo/schema dumps).
- **Feed** that knowledge into the LLM instruction (domain-aware prompt); respect approved definitions.
- **Generate** the proposed ontology combining **all three layers**; tag each concept with its **layer**, its **sources (one or more)**, evidence, technical mapping, review status, and **typed, directional relationships with confidence**.
- **Distinguish:** existing approved / new / possible match / **conflict (show both definitions for a person to resolve)** / AI-inferred / unresolved. Don't silently merge different meanings.
- **Validate** the LLM output against a **structured schema** in the backend.
- **Deliverables:** scope flow, retrieval service, prompt templates, generation service, output schema, tests + example results.

### Phase 4 — Business document ingestion — ✅ DONE (see `reports/Phase 4 - business document ingestion.md`)
*Built: `knowledge/ingest.py` (txt/md/csv/tsv/xlsx/docx extraction — docx dependency-free; pdf refused honestly), terms staged as Draft proposals with per-document provenance (CUSTOMER_PROVIDED), never overwriting an existing concept; API `/ingest` + `/proposals`; 15 tests green. Review/approve reuses the Phase 2 lifecycle.*
- **Upload** PDF / DOCX / XLSX / CSV (start from formats already supported; add others where practical); validate file type & size.
- **Extract** terms, definitions, synonyms, activities, relationships, rules — with **per-document provenance**.
- **Review before approve:** extracted items are proposals until a person accepts them; nothing auto-trusted.
- **Deliverables:** upload API, extraction pipeline, provenance tracking, review workflow, tests.

### Phase 5 — Review, validation & publishing — ✅ BACKEND DONE (see `reports/Phase 5 - review validation and publishing.md`)
*Built: `knowledge/validate.py` (missing definition/provenance, duplicates, dangling/self/circular refs; errors block, warnings don't), `knowledge/publish.py` + `k_versions` (publish only approved+validated, immutable numbered snapshots, versions/diff), API validate/publish/versions/diff; 19 tests green. Review lifecycle + audit were done in Phase 2. **Remaining:** the React review screen (front-end), wiring these endpoints.*
- **Review UI:** view/edit/add/remove concepts & relationships across all three layers; resolve conflicts; see source + provenance; audit trail.
- **Validation service:** missing definitions, duplicates, invalid/circular relationships, unresolved references, missing provenance, wrong domain, structural consistency (consider SHACL where it fits).
- **Publishing:** only **approved** versions become active; keep prior versions; **version compare / diff**; controlled updates.
- **Deliverables:** review UI, validation service, approval workflow, version management, tests.

### Phase 6 — CPG Knowledge Graph *(DONE — polish)* — ✅ POLISH DONE (see `reports/Phase 6 - knowledge graph validation.md`)
*Built: `knowledge_graph/validate.py` (per-edge record-level integrity with orphan detection; duplicate/unresolved identity; schema-level `declared` vs record-level `match_pct`/`sound` kept distinct), API `GET /api/kg/{oid}/validate`; 7 tests green.*
- **Add:** a graph **validation report** (every edge joins real records), and surface **duplicate / unresolved identity** matches. Keep schema-level vs record-level relationships distinct.
- **Tests:** graph-vs-source integrity.

### Phase 7 — End-to-end & hardening
- **One guided flow:** scope → load reference → upload docs → connect data → generate → review → approve → publish → build graph → explore.
- **Testing:** unit, integration, API, e2e, negative, data-integrity, performance, access-control (**tenant isolation** of customer knowledge), error handling.
- **Deliverables:** integrated flow, test report, performance report, deployment + env config docs, architecture doc, known limitations.

---

## 6. Governance / ownership

| Role | Owns |
|---|---|
| Platform team | The embedded Domain & Process reference knowledge |
| Domain / business experts | Validate terminology, definitions, process steps |
| Customer business owners | Approve customer-specific terms & ontology changes |
| Data engineers | Source connections, metadata, technical mappings |
| Ontology / KG engineers | Ontology structure & graph models |
| Security / platform | Access, tenancy, deployment |

Principle: **AI proposes · evidence supports · domain owners approve · the platform versions and publishes.** No auto-publish of unreviewed AI knowledge.

---

## 7. Guardrails (do / don't)
- **Do:** CPG only now; Personal Care R&D/Formulation first; keep it extensible; reuse existing modules; keep the three layers + three provenance sources distinguishable; ground the graph in real records.
- **Don't:** build other industries now; replace working features; present AI guesses as official standards; add new infra or paid deps; start Semantic/Context layers; fake features with mock responses; let one customer's knowledge touch another's.

---

## 7b. Known issues (deferred — fix after all phases are built)

| Issue | Where | Notes |
|---|---|---|
| **8 `test_ask` failures** — contract drift in the Ask engine | `ontology/ask.py`, `tests/integration/test_ask.py` | Pre-existing, unrelated to the CPG build. For questions that match a certified metric/catalogue, `ask.ask()` short-circuits to an answer and returns `answerable: True`, so the tests' scripted unsafe-SQL stubs are never reached. The unsafe SQL is **not executed** (safe); only the `answerable` field / `note` disagree with the tests. Needs a semantics decision on when Ask should answer from a metric vs attempt SQL. **Decision (2026-12-02): fix these once all phases are complete.** |

All other suites pass, including Phase 2 and the semantic/autopilot/bundle fixes.

## 8. Order of work
**Phase 2 (Domain CRUD + Process repository)** → **Phase 3 (3-layer, domain-aware generation)** → **Phase 4 (document ingestion)** → **Phase 5 (validation + publish)** → **Phase 6/7 polish + e2e**. Phases 1 and 6 are done bar their docs/reports.
