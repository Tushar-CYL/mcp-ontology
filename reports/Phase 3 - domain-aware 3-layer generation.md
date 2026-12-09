# Phase 3 — Domain-aware, 3-layer generation (completion report)

*Scope: generate a proposed ontology that combines all three layers — the Data
built from the connected data, and the reusable Domain and Process knowledge —
retrieving only what the chosen scope needs, and tagging every concept with its
layer, its sources, its review status and typed relationships.*

---

## What shipped

| Piece | File | What it does |
|---|---|---|
| Scope-aware retrieval | `knowledge/retrieve.py` | `scopes()` builds the Industry → Domain → Function → Subdomain tree from the shipped foundations. `retrieve()` returns the **trusted** (Approved/Published) Domain concepts + Process activities for a scope, and can **narrow to what the data shows** (`relevant_to`) so generation sees a relevant slice, not a blind full-repo dump. |
| Three-layer assembly | `knowledge/assemble.py` | Combines the Data ontology `view` with the retrieved Domain/Process knowledge into one tagged proposal. Every concept gets `ontology_layer`, a `provenance` **list**, `approval_status`, typed/directional/confidence relationships, its technical mapping (tables/records) and evidence. Classifies each match and `validate()`s the result. Writes nothing — it is a proposal. |
| API | `api/knowledge_routes.py` | `GET /api/knowledge/scopes` (the scope tree) and `GET /api/onto/{oid}/generate?repo=&relevant=` (the validated three-layer proposal for a built ontology). |

## The "distinguish" classifications (build-plan §Phase 3)

| Classification | Meaning |
|---|---|
| `approved_existing` | A data thing matches trusted Domain knowledge and its meaning came from that knowledge or a person. |
| `conflict` | It matches, but a **customer** meaning differs from the standard — both are shown, a person decides (never silently merged). |
| `possible_match` | It matches a known concept by name, but its meaning is still an AI/engine guess to confirm. |
| `ai_inferred` | A data thing with no known concept, named by the AI. |
| `data_only` | Structure present in the data, not in the standard. |
| `unresolved` | A concept the standard expects, not seen in the data. |

## Tags carried on every concept (build-plan §3)

`ontology_layer` · `provenance` (list) · `approval_status` · `classification` ·
`by` · `in_data` · `tables` / `records` (technical mapping) · `relationships`
(typed, directional, with confidence and the layer each belongs to) · `evidence`.

The **Process** layer rows also carry `stage` and `grounded_in_data` — which of an
activity's produced/used concepts are actually present in the data.

## Tests (all green — 16)

| Suite | Count | Covers |
|---|---|---|
| `test_knowledge_retrieve.py` | 5 | scope tree, trusted-only retrieval, drafts excluded, narrowing to the data, empty narrowing |
| `test_knowledge_assemble.py` | 7 | standard → DOMAIN/approved_existing with provenance; absent concepts → unresolved; customer vs standard → conflict; AI match → possible_match; Process layer grounded; summary counts; validation catches a broken proposal |
| `test_knowledge_generate_api.py` | 4 | scopes endpoint; a valid three-layer proposal over HTTP; `relevant` narrowing; 404 on a missing ontology |

## API surface

```
GET /api/knowledge/scopes                              the scope tree + counts
GET /api/onto/{oid}/generate?repo=&relevant=           the validated 3-layer proposal
```

## Design decisions

- **Retrieval reads the governed store, scopes read the shipped metadata.** The
  tree of what foundations exist comes from `knowledge/data/*.json`; the
  knowledge fed to generation comes from the store (so a team's edits count).
- **Assembly is read-only.** It proposes; approving/publishing stays with the
  governed store (Phase 2) and the review UI (Phase 5). No auto-merge.
- **`relevant_to` keeps generation honest.** Narrowing to the names the data
  shows avoids proposing concepts the data cannot support, and still keeps the
  Process activities that touch a kept concept.

## Next (Phase 4)

Business-document ingestion: upload PDF/DOCX/XLSX/CSV, extract terms /
definitions / synonyms / activities / relationships with **per-document
provenance**, as proposals a person reviews before they are trusted.
