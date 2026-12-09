# Agentic RAG Chatbot + Memory — Architecture Assessment & Phased Plan

*No implementation code yet. This is the repository analysis, architecture
assessment, incompatibility/migration risks, and a phased plan with acceptance
criteria — per the implementation instructions.*

**Owner decisions (confirmed):**
- **PostgreSQL = full migration — application state AND the customer data plane** (accepted as a multi‑week effort).
- Build the agentic loop **on our existing engines** (supervisor pattern; reuse services), following all the principles/features in the owner's architecture prompt.
- **Memory** = cross‑session + learned facts.
- **Auto charts/tables (ECharts)** when the question fits.
- **Two separate chat sections** (see §1a).
- **Permissions = all business rules**, enforced server‑side (deterministic).

### 1a. The two chat sections (distinct products)
| Chat | Scope | What it must do |
|---|---|---|
| **Layers chat** | the 3 layers (Ontology + Semantic + Context) | answer across the three layers; some answers return charts/tables |
| **"Chat with data"** (main) | everything | the section the owner's architecture prompt governs: the full supervisor workflow, **reports (versioned, reproducible, auditable, no silent overwrite of an approved version)**, exports, **semantic‑first read‑only SQL**, **multi‑chart ECharts reports**, all business‑rule permissions |

---

## 0. CORRECTION — a `backend/` already implements much of this

A dedicated **`backend/`** (FastAPI + PostgreSQL, separate from the DuckDB app)
already builds a large part of the target architecture. **It must be finished and
wired, not rebuilt.** Verified by reading the code (not run — see env gap).

**Already scaffolded in `backend/`:**
- **Postgres schemas (migrations 0001–0010):** `app` (users, **conversation**, **conversation_turn**, report instances, `audit.query_log`), `ontology`, `semantic` (glossary **+ `embedding vector(384)` + HNSW**), `analytics`, **`graph` (Apache AGE)**, `reporting_ro` read-only role, **RLS policies (permissions)**, pgvector indexes. Extensions required: `vector, pg_trgm, age, pg_textsearch, pgcrypto`.
- **4 MCP tool modules** `app/mcp/` (ontology/kg/semantic/context) + `servers.call_tool`.
- **Supervisor** `app/supervisor/` : intent classify → 4 layer agents → **semantic-first SQL** (`sql/compiler.py` → `sql/executor.py` runs as **`reporting_ro`, read-only**, `sql/validator.py`) → presenter (surfaces: kpi/chart/table/report/explain/refuse/clarify) → **typed event stream** → **audit log** → **versioned reports** from 5 JSON blueprints + **CSV/XLSX export**.
- **Guardrail** `numbers_bound` (numbers only from SQL rows). **Permissions** via role entitlements (manager/director) + RLS.
- **ETL scripts** `scripts/` (`load_age_graph`, `load_analytics`, `seed_metrics`).
- **Tests** `tests/test_phase1_counts.py`, `test_phase2_policies.py`.
- **RAG infra**: glossary embeddings + HNSW; `kg_tools.graph_rag_search`.
- **Memory infra**: `app.conversation` / `app.conversation_turn` tables + `context_tools.get_session_memory`.

**Missing / incomplete for the owner's asks:**
| # | Gap | Evidence |
|---|---|---|
| 1 | **LLM not wired** — "think & research before answering" + business narrative | no `EYQ`/`llm`/`openai`/`complete()` anywhere in `backend/app`; agents are deterministic templates |
| 2 | **Memory not wired into the turn** | tables + `get_session_memory` exist, but `context_agent` calls `get_user_scope` only; no recall/write-back, no learned-facts |
| 3 | **RAG not driving answers** | embeddings/`graph_rag_search` exist; embedding generation + use in reasoning not evident |
| 4 | **Charts** | `artifact.ready` emits `kind: chart/table/kpi` + columns/rows, but **no ECharts spec** is generated server-side; "auto-chart when it fits" needs finishing |
| 5 | **The separate 3-layer chat** (Ontology+Semantic+Context) | backend targets "Chat with Data" only; the 3-layer chat is not here |
| 6 | **Postgres migration incomplete** | ontology/kg/context MCP tools still bind the **DuckDB `layer`** via `mcp/context.py`; only semantic SQL + reports + audit hit Postgres. ETL scripts exist to populate PG but tools don't read PG yet |
| 7 | **Frontend wiring** | new backend (`app/api/v2.py`) not confirmed wired to the UI's two chats |
| 8 | **Environment** | reporting DB on **:5434 is down** (only :5432 up); migrations/tests **not runnable** here right now |

---

## 1. Repository analysis — what already exists (reuse, don't rebuild)

| Area | Where | Reuse for the chatbot |
|---|---|---|
| **LLM client** | `agent/llm.py` `EYQClient` — Azure‑OpenAI chat, prose‑only, JSON via `extract_json_object`, mock mode, retries, rate‑limit handling | The agentic loop calls this directly. **No LangGraph needed** — we orchestrate plan/route/reason in Python. |
| **Number guardrail** | `agent/guardrails` — rejects an answer stating a number the evidence pack doesn't contain | Keep as the "all numbers traceable" enforcement. |
| **Ontology Q&A** | `ontology/ask.py` — pick things → catalogue → AI‑drafted SQL → safety check → run → cite fields | The **Ontology tool** in the loop. |
| **Global chat** | `ontology/chat.py chat()` — spans ontology + KG + semantic + context | Current spine; the supervisor supersedes/wraps it. |
| **Context layer** | `context/assemble.build_context`, `context/question.py`, `api/ctx_routes.py` (insights, graph, gaps, pack, feedback, checks) | The **Context tool**; already does link→traverse→check→pack→answer. |
| **Context charts** | `frontend/src/pages/context/charts.ts`, ECharts installed | Reuse for auto charts; chart logic already exists. |
| **Semantic layer** | `semantic/definitions.py` (metrics, `metric_insights`, trend, grain, status), `api/sem_routes.py` | The **Semantic tool**; traceable certified metrics. |
| **Knowledge graph** | `knowledge_graph/*` virtual graph over DuckDB: `neighbours`, `reach`, `path`, `entity`, `validate` | The **KG tool**; "understand nodes & how they connect" = traverse + path + validate. |
| **MCP surface** | `api/mcp_server.py` `TOOLS` + `allowed_tools`/`call_tool`, per‑layer scope | **Already the 4‑layer tool surface.** Reuse instead of standing up 4 new FastMCP servers. |
| **Identity** | `api/auth.py` tokens + `strata_user` cookie | Key per‑user memory off this identity. |
| **Chat/report UIs** | `pages/chat/GlobalChat.tsx` (data chat), `pages/chat/ReportCanvas.tsx` (reports), `ContextTool.tsx`, `SemanticTool.tsx`, Ontology Ask | The four chats already have homes; we upgrade them. |
| **Persistence (today)** | DuckDB via `knowledge_graph/store.open_graph`; registry `eo_*`, knowledge `k_*`, `metric_definitions`, review tables | Split by role — see §3. |

**Not present today (net‑new):** any **memory / per‑user conversation / learned‑facts** store; an **agentic supervisor** (plan/route/retry/clarify); an **answer formatter** that chooses prose vs table vs chart; a **PostgreSQL** adapter.

---

## 2. Proposed components & integration points

| New component | What it does | Integrates with |
|---|---|---|
| **Agentic supervisor** `agent/supervisor.py` | think → clarify? → plan → route to Ontology/KG/Semantic/Context tools → gather cited evidence → reason → compose answer; retries on tool failure | Calls existing layer services + `mcp_server.call_tool`; uses `EYQClient`; enforced by `guardrails` |
| **Memory store** `memory/` + Postgres | per‑user cross‑session memory: past Q&A, cited answers, **learned/confirmed meanings**; recall relevant memory into the prompt | Keyed by `strata_user`; read/written by the supervisor; a "save as company meaning" writes back to the semantic/ontology layer |
| **Answer presenter** `agent/present.py` | decides prose / table / chart from the question + result shape; emits an **ECharts** spec + a table model | Reuses `context/charts.ts`; returned in the chat envelope |
| **Postgres persistence adapter** | app‑state system of record (see §3) behind the current registry/store APIs | Behind `ontology/registry.py`, `knowledge/store.py`, review, metrics, memory, reports |

**Answer contract (every chat reply):** `{ answer_markdown, facts[] (each with citation+provenance), chart?(echarts spec), table?(columns+rows), plan[] (what it did), sources[], confidence }`. Numbers must appear in `facts` with a citation or the guardrail rejects them.

---

## 3. PostgreSQL — full migration (app state + data plane): scope & risks

**Owner chose full migration.** DuckDB does two jobs today; both move to Postgres.

| Job | What it is | Migration work |
|---|---|---|
| **(a) Application state** | `eo_*` registry, `k_*` knowledge store, `metric_definitions`, review/audit, (new) memory & reports | Port schema + DuckDB‑dialect writes to Postgres; preserve the `graph` `sql/one/lock/con` contract so call sites don't churn. Moderate. |
| **(b) Analytical data plane** | reads customer **CSV/Parquet/Excel/SQLite/DB** sources, the **virtual knowledge graph** over real records, **profiling / metrics / Ask SQL** — all DuckDB dialect on millions of rows | **Large.** Every source must be **ETL‑loaded into Postgres** (no file‑reading like DuckDB), and all analytical SQL **rewritten to Postgres dialect** (`FILTER`, `date_trunc`, `read_csv_auto`, `json_array_length`, view‑over‑file `table_ref`, profiling). The KG, metrics, Ask and context packing all rebuild on Postgres. |

**Honest tradeoff I'm obligated to state (then proceed on your call):**
- Postgres is a **row‑store OLTP** engine; DuckDB is a **columnar OLAP** engine. On the 3.48M‑row CPG set (and larger), analytical scans/aggregations will be **noticeably slower** on vanilla Postgres, and "connect any file/DB instantly" becomes "ETL it into Postgres first." This is a real change to the product's core speed story, and the owner's own rules ("don't replace the architecture") sit in tension with it.
- **Mitigation options for Phase 1 design (pick during Phase 1, not blocking):**
  1. **Postgres as the single store**, tuned (indexes, partitioning, `citus`/columnar extension) — simplest mental model, accept slower OLAP.
  2. **Postgres = system of record; a DuckDB analytics cache** attached to Postgres (`postgres_scanner`) for heavy scans — keeps speed, Postgres stays the source of truth. *(Recommended if speed matters.)*

**DECIDED (owner): option 1 — Single Postgres, everything, no DuckDB.** All state and all customer data live in and are queried from Postgres; DuckDB is removed as the engine. Analytics performance is addressed with Postgres tuning (indexes, partitioning, and a columnar extension where it helps). This is a core re‑platform; it proceeds incrementally behind `STRATA_PG` with DuckDB kept working until parity is proven, then removed.

**Other risks:** concurrency/locking (`graph.lock` → Postgres transactions + a connection pool); the `graph` object is passed everywhere (adapter must keep its contract); tests assume a file DB (need a Postgres test fixture — a disposable container or a CI service); connectors that currently read files must become loaders.

---

## 4. Phased plan (feature‑flagged, tested each phase, no mock data in prod flows)

> Sequencing: the full Postgres migration (Phase 1) is **foundational** — the data chat, reports and memory all persist/query there. We prototype the agentic loop + memory against the current stack **in parallel** and re‑point them to Postgres as Phase 1 lands, so the migration doesn't fully block visible progress.

| Phase | Scope | Depends on | Acceptance criteria |
|---|---|---|---|
| **1a. Postgres — app state** | registry `eo_*`, knowledge `k_*`, metrics, review/audit on Postgres behind the `graph` contract; flag `STRATA_PG`; Postgres test fixture | — | existing suite passes against Postgres app‑state; parity + rollback verified |
| **1b. Postgres — data plane** | source loaders (file/DB → Postgres tables), rewrite profiling/KG/metrics/Ask SQL to Postgres (or the DuckDB‑cache option in §3); | 1a | a source loads; ontology + KG + metrics + Ask reproduce the DuckDB results on the CPG set; perf measured & recorded |
| **2. Memory store** | per‑user cross‑session memory + learned facts; recall into prompts; "save as company meaning" write‑back | identity (have); PG (1a) | prior Q&A + saved meanings recalled next session; reused by Semantic/Ontology; per‑user isolation tested |
| **3. Agentic supervisor** | think→clarify→plan→route(4 tools)→evidence→reason→answer; retries; deterministic services for data/metrics/permissions/validation, LLM for intent/planning/SQL‑draft/narrative; flag `STRATA_AGENT` | engines (have); memory (2) | multi‑layer questions answered with **every number traced** (guardrail); clarifies when ambiguous; graceful when a layer has nothing |
| **4. Auto charts/tables presenter** | choose prose/table/chart; ECharts spec + table model | supervisor (3); charts.ts (have) | a question that suits a chart/table gets one; values match cited data; prose‑only when a chart adds nothing |
| **5a. Layers chat** | wire supervisor+memory+presenter into the **3‑layer** chat (Ontology+Semantic+Context) | 2–4 | answers in the new contract across the three layers; existing behaviour preserved behind the flag |
| **5b. "Chat with data" (main)** | the full section per the owner's architecture prompt: supervisor over everything, semantic‑first read‑only SQL, exports, all business‑rule permissions | 1b, 2–4 | answers "across all of it"; all numbers traceable; read‑only SQL enforced; permissions applied |
| **6. Reports (in Chat with data)** | multi‑chart ECharts reports; **versioned, reproducible, auditable; never silently overwrite an approved version** | 1, 3, 5b | a report reproduces from its inputs; editing an approved report makes a new version with an audit trail |
| **7. Hardening** | all business‑rule permissions (deterministic), read‑only SQL enforcement, performance, security review; **fold in the 8 deferred `test_ask` fixes** | all | read‑only guarantee on generated SQL; business rules enforced server‑side; perf within budget; security notes |

**Business rules / permissions source:** start from the existing `ontology/business_rules.py` (plain‑language rules checked on data, owner‑activated) and the governed layers' ownership/roles; **define the actual permission rules with the owner** (who may see which sources/metrics/records). This is the remaining input needed for Phases 5b/7.

**Cross‑cutting (every phase):** files created/modified, integration explanation, DB changes, tests + results, known limitations, security considerations, acceptance status — reported at phase close.

**Known related debt to fold into Phase 7:** the 8 deferred `test_ask` failures (Ask engine answerable‑semantics / unsafe‑SQL contract drift) bear directly on "strictly controlled read‑only execution" — resolve them here.

---

## 5. Confirmed inputs & the one remaining input
Resolved by the owner:
- **Postgres scope** — full migration, app state **and** data plane (weeks; §3).
- **Data chat** — it's the main "Chat with data" section governed by the owner's architecture prompt; the 3‑layer chat is separate (§1a).
- **Permissions** — enforce **all business rules**.

Still needed (for Phases 5b/7, not blocking Phase 1):
- **The actual permission/business rules** — who may see which sources, metrics, records; any row/column‑level masking beyond the current personal‑data masking. I'll start from `ontology/business_rules.py` + layer ownership and confirm the specific rules with the owner.
- **Phase 1 storage approach** (§3): single tuned Postgres, or Postgres‑of‑record + DuckDB analytics cache. Decided at Phase 1 start.
