# Manager layer alignment plan

Date: 2 Dec 2026.

Maps the manager’s product story to what is already built (CPG phases 2–6) and what the UI must show next.

---

## 1. Manager’s product story (target)

```
1. Connect with any source
2. Ontology
      2.1 Data (tech)     ← tables, columns, keys from connected data
      2.2 Domain          ← business concepts & meanings
      2.3 Process         ← activities & flow
3. Knowledge graph / Semantic / Context
4. Analysis / Chat with data
5. Decision apps
```

Accelerator path:

```
Data  →  Accelerator  →  AI LLMs / Apps
           ├── Ontology (Data + Domain + Process)
           └── KG / Semantic / Context
```

This matches industry patterns (Palantir Ontology, Fabric IQ, agentic semantic stacks): **connect → meaning → graph/metrics/context → ask → act.**

---

## 2. CPG build plan status (backend)

| Phase | Plan item | Status | In UI? |
|---|---|---|---|
| 1 | CPG data generator | ✅ Done | Via connect / sample data |
| 2 | Domain + Process repositories (governed) | ✅ Done (API + tests) | ✅ Domain + Process panels in Ontology |
| 3 | 3-layer domain-aware generation | ✅ Done (API) | ✅ Accelerate → Generate proposal |
| 4 | Business document ingestion | ✅ Done (API; PDF honest refuse) | ✅ Accelerate → path ingest |
| 5 | Validate + publish + versioning | ✅ Backend done | ✅ Accelerate validate / publish + Domain status |
| 6 | KG validation (schema vs record) | ✅ Done (API) | ✅ KG validate panel under graph |
| 7 | Guided e2e + tenant isolation | ✅ Hard e2e (two datasets) | Tenant isolation still open |

**Verdict (Dec 2026):** Manager journey is visible in UI — Ontology **Data · Domain · Process · Accelerate**, then KG/Semantic/Context, Chat with data, Decision apps. Harder separate-dataset e2e is green.

---

## 3. What the UI reflects today

| Manager step | Current UI | Gap |
|---|---|---|
| 1. Connect any source | **Connect** in primary nav + onboarding | Done |
| 2.1 Data ontology | Ontology → **Data** layer | Done |
| 2.2 Domain | Ontology → **Domain** (list / filter / approve) | Done |
| 2.3 Process | Ontology → **Process** (flow + rework loops) | Done |
| 3. KG / Semantic / Context | Nav meaning stack + KG validate panel | Done |
| 4. Analysis / Chat | Global Chat + Ontology Ask | Present; rename/position as **Chat with data** |
| 5. Decision apps | Agents + Use anywhere | Present; rename group as **Decision apps** |

---

## 4. Recommended IA (domain-specific, CPG-first)

Primary journey (sidebar):

1. **Connect** → `/onboarding` (and ontology connect for a new build)
2. **Ontology** → `/tools/ontology` with three tabs/modes: **Data · Domain · Process**
3. **Knowledge graph** → `/tools/graph`
4. **Semantic** → `/tools/semantic`
5. **Context** → `/tools/context`
6. **Chat** → `/chat` (analysis)
7. **Decision apps** → `/agents` (+ link to Use anywhere)

Inside Ontology (domain tools that impress):

- **Data:** today’s Simple Ontology (tech meaning grounded in tables)
- **Domain:** governed concepts from `/api/knowledge/foundation/...` (approve / conflict / provenance)
- **Process:** R&D formulation flow from process API (spine + rework loops)
- **Accelerate:** scope → retrieve → generate 3-layer proposal → review → publish (Phases 3–5 wired in UI)

---

## 5. Build order (best result, least thrash)

1. **Nav + IA** — match manager’s five steps (this sprint).
2. **Ontology Domain + Process panels** — read/approve against existing APIs (closes the biggest “not in UI” gap).
3. **Accelerator strip** — generate proposal + proposals list + validate/publish buttons.
4. **Document ingest UI** — Phase 4 endpoint.
5. **Phase 7 guided flow** — one wizard: Connect → Scope → Docs → Generate → Review → Publish → Graph → Chat.

---

## 6. What “done” means for the manager demo

A CPG Personal Care R&D demo should show:

1. Connect CPG tables  
2. Ontology with **three layers labelled** Data / Domain / Process  
3. Open KG of real records, then Semantic metric, then Context answer  
4. Chat across layers  
5. Hand off via Agents / Use anywhere  

Until Domain/Process/review UI ships, the story is only half-visible even though the backend is ready.
