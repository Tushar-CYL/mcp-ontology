# Phase 4 — Business-document ingestion (completion report)

*Scope: a customer uploads their own documents; we extract the terms, synonyms
and definitions and stage them as **Draft** proposals in the governed store,
each tagged with the document it came from and the provenance
`CUSTOMER_PROVIDED`. Nothing is trusted until a person reviews and approves it.*

---

## What shipped

| Piece | File | What it does |
|---|---|---|
| Ingestion pipeline | `knowledge/ingest.py` | Validates the file (type + size), extracts text, pulls `{term, synonyms, definition}` entries, and stages each new one as a **Draft** in the governed store with provenance `CUSTOMER_PROVIDED` and the source document recorded. An existing concept is **never overwritten** by an upload (reported as `existing`). |
| API | `api/knowledge_routes.py` | `POST /api/knowledge/foundation/{repo}/ingest` (ingest a document by path) and `GET /api/knowledge/foundation/{repo}/proposals` (list what's staged for review). |

## Supported formats (no new dependency)

| Format | How | Notes |
|---|---|---|
| `.txt` / `.md` | read as text | forgiving glossary grammar (`Term: def`, `Term (syn): def`, `Term \| syn \| def`) |
| `.csv` / `.tsv` | columns | uses a recognised header (term / definition / synonyms), else first two columns |
| `.xlsx` | openpyxl (already used) | same column detection |
| `.docx` | read `word/document.xml` from the zip and strip tags | **dependency-free** — no python-docx needed |
| `.pdf` | — | refused with a clear message: needs the optional `pypdf` parser the platform doesn't ship; export to .docx/.csv/.txt. **Not faked.** |

## Review before trust (reuses Phase 2)

Ingested items land as **Draft** and flow through the existing lifecycle
(Draft → In Review → Approved → Published). Trusted-only retrieval (Phase 3)
ignores Drafts, so an upload can't influence generation until a person approves
it. The same provenance list means a customer term that matches a standard one
simply carries both sources.

## Tests (all green — 15)

| Suite | Count | Covers |
|---|---|---|
| `test_knowledge_ingest.py` | 11 | extract from txt / docx / csv / xlsx; stage Drafts with provenance + source document; drafts not trusted until approved; never overwrite an existing concept; `proposals()` lists only staged drafts; PDF / unknown-type / missing-file refused |
| `test_knowledge_ingest_api.py` | 4 | ingest + list over HTTP; review → approve; PDF path → clear 400; no overwrite of an approved concept |

## API surface

```
POST /api/knowledge/foundation/{repo}/ingest       {path, layer?, by?}  -> staged Draft summary
GET  /api/knowledge/foundation/{repo}/proposals     the Drafts waiting for review
```

## Design decisions

- **Reuse, don't rebuild.** Extraction reuses the glossary grammar from
  `knowledge/customer.py`; review reuses the Phase 2 lifecycle; storage reuses
  the governed store. Ingestion only adds the file-reading + staging layer.
- **Honest about PDF.** No `pypdf`/`pdfplumber` is installed and the guardrails
  forbid new paid/infra deps, so PDF is refused with guidance rather than
  guessed at or faked.
- **Per-document provenance, never auto-trusted.** Every item records its source
  document and sits as a Draft until approved — the plan's "review before
  approve".

## Known limitation (deferred)

- **Tenant isolation.** Ingested customer terms currently stage into the chosen
  repository's store. Keeping one customer's uploaded knowledge from another's
  is the Phase 7 "tenant isolation" item; for the single-tenant pilot the
  Draft + `CUSTOMER_PROVIDED` tagging keeps it clearly separate from the shipped
  platform knowledge.
- **Activities / relationships / rules** extraction from free text needs the LLM
  and is not attempted yet (terms/definitions/synonyms are extracted reliably
  without it); it can be layered onto the same pipeline in a later pass.

## Next (Phase 5)

Review, validation & publishing: a review UI across all three layers, a
validation service (missing definitions, duplicates, invalid/circular
relationships, missing provenance), and publishing only approved versions with
version compare / diff.
