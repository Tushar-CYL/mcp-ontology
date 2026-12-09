# Phase 2 — Domain & Process repositories (completion report)

*Scope: the manager's three ontology layers. Layer 1 (Data) already builds from
the connected data. This phase makes Layers 2 and 3 — **Process** and **Domain** —
real: embedded, team-editable, governed knowledge, built on one storage engine,
with a review lifecycle and the §3 governance fields.*

---

## What shipped

| Piece | File | What it does |
|---|---|---|
| Governed store engine | `knowledge/store.py` | One DuckDB-backed store for reusable knowledge, keyed by repository + layer + id. Holds the §3 fields as **separate columns**: `ontology_layer`, `provenance` (a list), `approval_status`, `version`, `confidence`, `created_by` / `updated_by`, and typed, directional relationships with confidence. CRUD, search/filter, a Draft → In Review → Approved → Published lifecycle, an audit trail, and idempotent seeding. |
| **Domain** layer | `knowledge/domain.py` | Seeds the 17 embedded CPG concepts into the `DOMAIN` layer (Approved, provenance `PLATFORM_REFERENCE`); team can add / edit / approve / version. A `Matcher` recognises a thing by term or synonym (case/plural-insensitive), using **trusted** concepts only by default. |
| **Process** layer (NEW) | `knowledge/process.py` + `knowledge/data/cpg_personal_care_process.json` | The CPG R&D / Formulation flow as 9 governed activities (Concept → Formulation → Lab Trial → Stability → Validation → Approval → Pilot Batch → Launch). `flow()` orders the spine and surfaces the **rework loops** (a failed Stability Test `repeats_to` Formulation; a failed Quality Release `branches_to` Pilot Batch). |
| API | `api/knowledge_routes.py` | Read, seed, add, edit, review/approve and delete both layers over HTTP, plus the process flow and the audit trail. Registered in `api/server.py`. |

## The governance model (from §3 of the build plan)

- **A concept can have more than one source.** `provenance` is a list, so a term
  can be `PLATFORM_REFERENCE` *and* `CUSTOMER_PROVIDED` at once; `add_provenance`
  appends a source without dropping the others.
- **Conflicts are resolved, not auto-overwritten.** Editing an **Approved** (or
  Published) item re-opens it to *In Review* rather than silently replacing the
  approved meaning.
- **Re-seeding never clobbers a team's edit.** `seed` inserts a shipped concept
  only if its id is absent; a concept a team changed survives a platform update.
- **Every change is audited** (created / updated / status / deleted, with who).

## Relationships are typed, directional and confident

Each relationship is `{predicate, target, direction, confidence}` — e.g.
`proc.stability —repeats_to→ proc.formulate` (confidence 0.5), not just a
cardinality. Cross-layer links join a Process activity to the Domain concept it
`produces` or `uses` (e.g. Formulation **produces** Formula).

## Tests (all green)

| Suite | Count | Covers |
|---|---|---|
| `tests/integration/test_knowledge_store.py` | 14 | fields as columns, relationship defaults, validation, versioning, re-open on edit, lifecycle transitions, search, delete, seeding, repo counts |
| `tests/integration/test_knowledge_domain.py` | 6 | seed 17 concepts, idempotent re-seed keeps edits, matcher (term/synonym/plural), trusted-only matching, add/approve |
| `tests/integration/test_knowledge_process.py` | 6 | seed 9 activities, flow order, rework loops, typed/directional/confidence rels, matcher, team add/approve |
| `tests/integration/test_knowledge_api.py` | 10 | read+seed+flow, status filter, add/edit/review/approve, illegal transition → 400, re-open on edit, branching rel, bad layer → 404, delete+audit, idempotent seed, repository list |

## API surface

```
GET    /api/knowledge/foundation                             repositories + per-layer counts
POST   /api/knowledge/foundation/{repo}/seed                 load the shipped seeds (idempotent)
GET    /api/knowledge/foundation/{repo}                      both layers + the process flow
GET    /api/knowledge/foundation/{repo}/{layer}?status=      items in a layer (domain|process)
POST   /api/knowledge/foundation/{repo}/{layer}              add an item (Draft)
PUT    /api/knowledge/foundation/{repo}/{layer}/{cid}        edit (re-opens an approved item)
POST   /api/knowledge/foundation/{repo}/{layer}/{cid}/status move along the lifecycle
DELETE /api/knowledge/foundation/{repo}/{layer}/{cid}        remove
GET    /api/knowledge/foundation/{repo}/audit?layer=&cid=    the decision trail
```

## Design decisions

- **Why a new store, not `eo_items`.** The Data layer lives per-ontology in
  `eo_items`. Domain and Process are **reusable across ontologies** (industry
  knowledge, not one customer's tables), so they get their own tables
  (`k_items`, `k_audit`, `k_seeded`) keyed by repository name.
- **`knowledge/repository.py` kept.** It stays the fast, read-only, in-memory
  view of the shipped JSON used during a build. `domain.py` is the writable,
  governed layer on top; once seeded, the store is the system of record.
- **DuckDB reserved words.** `at` is reserved, so audit/seed timestamps use
  `at_ts`.

## Not in this phase (by design)

- The **review UI** (view/edit/resolve conflicts on screen) is Phase 5; this
  phase brings the lifecycle *backend* forward so concepts have somewhere to go.
- **3-layer, domain-aware generation** (retrieve scope knowledge, feed the LLM,
  tag each concept with its layer and sources) is Phase 3.

## Next (Phase 3)

Domain-aware generation: a scope selector (Industry → Domain → Function →
Subdomain), retrieve only the relevant Domain + Process knowledge, feed it to the
generation step, and tag each proposed concept with its **layer**, its
**sources**, evidence, technical mapping and review status.
