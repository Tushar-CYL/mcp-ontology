# Phase 5 — Review, validation & publishing (completion report)

*Scope: make the governed knowledge safe to release — validate a repository, and
publish only approved, validated knowledge as numbered, immutable versions a
reviewer can compare and roll back. The review lifecycle (Draft → In Review →
Approved → Published) and the audit trail were built in Phase 2; this phase adds
the validation service and the versioning / publishing on top.*

---

## What shipped

| Piece | File | What it does |
|---|---|---|
| Validation service | `knowledge/validate.py` | `validate_repo()` checks a repository's Domain + Process knowledge for missing definitions, missing / unknown provenance, duplicate terms, dangling relationship targets, self references and circular relationships. Returns `{ok, issues, counts}`; `ok` is false only on an **error** (warnings don't block). The intentional rework loops (`branches_to`, `repeats_to`) are never counted as cycles. |
| Publishing & versioning | `knowledge/publish.py` (+ `k_versions` table) | `publish()` refuses a repository that fails validation, freezes every Approved/Published item as a numbered immutable snapshot, and moves items to `Published`. `versions()` / `version()` list and fetch; `diff()` compares two versions as added / removed / changed. |
| API | `api/knowledge_routes.py` | validate, publish, list versions, fetch a version, and diff endpoints. |

## Validation checks

| Code | Severity | Meaning |
|---|---|---|
| `missing_definition` | warning | a concept/activity with no meaning |
| `missing_provenance` | **error** | nothing records where it came from |
| `unknown_provenance` | **error** | a provenance tag outside the known set |
| `duplicate_term` | warning | two concepts in a layer mean the same word |
| `dangling_reference` | **error** | a relationship points at an id that doesn't exist |
| `self_reference` | **error** | a concept relates to itself |
| `circular_sequence` / `circular_containment` | warning | a cycle in `precedes` / containment predicates |

## Publishing rules

- **Only approved, validated knowledge is released.** Publish refuses if nothing
  is approved, or if validation finds an error.
- **Versions are immutable.** A published snapshot never changes when the live
  knowledge is edited afterwards; prior versions are always kept.
- **Diff** shows exactly what changed between any two versions, by layer + id.

## Tests (all green — 19)

| Suite | Count | Covers |
|---|---|---|
| `test_knowledge_validate.py` | 8 | seed validates clean; missing provenance / dangling / self reference → error; duplicate term / missing definition → warning; circular containment flagged; intentional process loops not flagged |
| `test_knowledge_publish.py` | 6 | freeze + mark Published; list/fetch versions; refuse on validation errors; refuse when nothing approved; diff added/changed; versions immutable after later edits |
| `test_knowledge_publish_api.py` | 5 | validate / publish / versions / version / diff over HTTP; publish refused (400) on invalid knowledge |

## API surface

```
GET  /api/knowledge/foundation/{repo}/validate?layer=     validation report
POST /api/knowledge/foundation/{repo}/publish             {by, notes?, require_valid?} -> new version
GET  /api/knowledge/foundation/{repo}/versions            the version list
GET  /api/knowledge/foundation/{repo}/versions/{n}        one version's snapshot
GET  /api/knowledge/foundation/{repo}/diff?a=&b=          what changed between two versions
```

## Remaining in Phase 5 — the Review UI (front-end)

The backend for review is complete: list/filter by status (Phase 2), edit
(re-opens an Approved item), resolve-a-conflict (edit + status), see source +
provenance + audit, validate, publish, diff. The **React review screen** that
presents all of this across the three layers is the remaining front-end piece —
it wires to the endpoints above and the Phase 2/3 endpoints. Built separately
when the visual layer is wanted, consistent with the backend-first cadence of
Phases 2–5.

## Next (Phase 6 / 7)

Phase 6 (Knowledge Graph) is already built — it needs a graph validation report
and duplicate/identity surfacing. Phase 7 is end-to-end wiring, tenant isolation
of customer knowledge, and hardening.
