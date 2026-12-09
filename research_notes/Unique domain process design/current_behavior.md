# Why Ontology Domain and Process stay on the previous dataset

Code reading only. No server was restarted and no files were edited. `reports/` was not used as evidence of runtime behavior. The 2 December 2026 symptom (Data changes after another dataset is connected; Domain and Process do not) was not re-observed in a running UI. The mechanism below is what the current code paths do.

The Ontology screen is `SimpleOntology` (`frontend/src/pages/ontology/SimpleOntology.tsx`). Its three tabs are not three views of one payload:

- **Data** renders `OntologyView` from `GET /api/onto/{oid}` (`api.ontoView`).
- **Domain** and **Process** render `DomainPanel` / `ProcessPanel` from `GET /api/knowledge/foundation/{repo}` (`api.knowledgeFoundation`). They never receive the ontology id.

There is a separate page, `frontend/src/pages/ontology/DataPage.tsx`, also titled “Data”. It is not the Ontology tab. It also loads `api.ontoView(oid)` and would change with the ontology. It does not feed Domain or Process.

## When a dataset is connected or an ontology is rebuilt, what updates the Data catalogue?

### Takeaway
Connecting data creates a new ontology id and fills that ontology’s registry from the connected tables. The Data tab reads that registry through `simple.view`. Rebuild reruns the same build for the existing ontology id. Neither path writes the Domain or Process store.

### Cited Findings
- The connect screen posts a new build, then navigates to the returned ontology id. `Connect.build` calls `api.ontoBuild` with the picked sources and any new paths. On success, `onBuilt` navigates to `/tools/ontology/{id}`. The industry foundation dropdown is optional and defaults to empty (`""`), sent as `repository: undefined`. The free-text “What is this data about?” field is `domain` on the build body, not the Domain tab. — [frontend/src/pages/ontology/Connect.tsx](frontend/src/pages/ontology/Connect.tsx) (`build`, lines 62–82; foundation `<select>` default option “None — build from the data alone”, lines 150–159)
- `POST /api/onto/build` (`onto_build`) connects any new file or database with `state.add_source`, then calls `simple.create_and_build(...)`. — [api/onto_routes.py](api/onto_routes.py) lines 172–182
- `create_and_build` allocates a new id with `unique_id` unless the caller passes one, creates the ontology with `sources=[{"source_id": s} for s in sources]`, and, only if `repository` is non-empty, stores `meaning` / `knowledge:repository` = `{"name": repository}`. It then calls `build`. — [ontology/simple.py](ontology/simple.py) `create_and_build`, lines 498–512
- `build` resets that ontology and runs `ENGINE`: `ontology.profile.profile_ontology`, `ontology.concepts.propose_concepts`, `ontology.mapping.map_properties`, `ontology.structure.propose_structure`, then publishes a version with `_approve_and_publish`. `ontology/simple.py` does not import `knowledge.domain` or `knowledge.process`. — [ontology/simple.py](ontology/simple.py) `ENGINE` lines 31–35; `build` lines 376–405
- `POST /api/onto/{oid}/rebuild` (`onto_rebuild`) calls `simple.build` again for that same id. It does not take a new source list and does not seed Domain or Process. — [api/onto_routes.py](api/onto_routes.py) lines 241–248
- The Data tab’s payload is `GET /api/onto/{oid}` → `full_view` → `simple.view` → `_view`. `_view` builds `things[].tables` from concept `members` and `things[].fields` from `meaning` items whose key starts with `column:`. The response `sources` are `onto["sources"]`. — [api/onto_routes.py](api/onto_routes.py) `onto_view` lines 236–239; [ontology/simple.py](ontology/simple.py) `_view` lines 602–617 and 708–712
- `Workspace` loads that payload with `api.ontoView(oid)` and, when `layer === 'data'`, passes it to `OntologyView`. Switching ontology uses `key={oid}`, so this state remounts. — [frontend/src/pages/ontology/SimpleOntology.tsx](frontend/src/pages/ontology/SimpleOntology.tsx) lines 139–141 and 184–187
- `simple.view` is memoized by `ontology/cache.py` per ontology id. The cache key includes the ontology id, so a newly created ontology is a different entry. The fingerprint includes that ontology’s registry rows, versions, and sources, so a rebuild of the same id is seen. This cache is not used by the Domain or Process requests. — [ontology/cache.py](ontology/cache.py) module docstring lines 1–16; [ontology/simple.py](ontology/simple.py) `view` lines 568–579
- If a reference repository name was stored, `ontology/meaning.py` `enrich` loads it with `knowledge.repository.load` and uses matches to mark Data-layer field meanings as standard. That writes meanings on the ontology, which the Data tab can show. It does not write `k_items`. A bad repo name is swallowed and does not stop the build. — [ontology/meaning.py](ontology/meaning.py) lines 528–538

### Inferences
- A second “connect” from the New screen is a second ontology, not an update of the first ontology’s tables. The Data tab changes because the URL ontology id changes and `_view` reads the new id’s concepts and columns.
- Rebuild updates the Data catalogue only for the ontology id being rebuilt, and only after `simple.build` rewrites that id’s registry. It cannot refresh Domain or Process, because those panels do not read `ontoView`.

### Gaps
- The live registry for the 2 December session was not queried, so the notes do not name the source ids that were connected that day.
- `full_view`’s extra wrapping beyond `simple.view` was not line-audited. The Data tab’s tables and fields come from `_view` as cited.

## What generates or loads Domain, and what generates or loads Process?

### Takeaway
The Domain and Process tabs load one governed repository from `k_items`. On first read of an empty repository they seed it from fixed JSON files. Nothing in the connect or rebuild path generates those items from the connected tables.

### Cited Findings
- `DomainPanel` and `ProcessPanel` both call `api.knowledgeFoundation(repo)`, which is `GET /knowledge/foundation/{repo}`. The ontology id is not an argument. `api.ontoGenerate` exists on the client and is not called anywhere under `frontend/`. — [frontend/src/pages/ontology/FoundationLayers.tsx](frontend/src/pages/ontology/FoundationLayers.tsx) lines 94 and 213; [frontend/src/api/client.ts](frontend/src/api/client.ts) lines 604–605 and 645–648
- `foundation_get` seeds on first read, then returns stored rows: `domain.concepts`, `process.activities`, and `process.flow`. — [api/knowledge_routes.py](api/knowledge_routes.py) lines 143–155
- Domain seed file: `knowledge/data/{name}.json`, concepts inserted by `domain.seed` → `store.seed`. Process seed file: `knowledge/data/{name}_process.json`, activities inserted by `process.seed` → `store.seed`. Default name is `cpg_personal_care` (`knowledge.repository.DEFAULT`). — [knowledge/domain.py](knowledge/domain.py) `_read_seed` / `seed` / `ensure_seeded` lines 26–63; [knowledge/process.py](knowledge/process.py) `seed_name` / `_read_seed` / `seed` / `ensure_seeded` lines 37–80; [knowledge/repository.py](knowledge/repository.py) line 24
- The only files in `knowledge/data/` are `cpg_personal_care.json` (concepts such as `cpg.brand`, `cpg.product`, `cpg.formula`) and `cpg_personal_care_process.json` (activities such as `proc.brief`, `proc.formulate`, `proc.bench_trial`). Both headers say `"domain": "CPG"`, `"subdomain": "Formulation Development"`, `"version": 1`, `"source": "standard"`. — [knowledge/data/cpg_personal_care.json](knowledge/data/cpg_personal_care.json) lines 1–39; [knowledge/data/cpg_personal_care_process.json](knowledge/data/cpg_personal_care_process.json) lines 1–36
- `store.seed` inserts a concept only when `(repo, layer, cid)` is absent. Existing ids are counted as `skipped` and left as stored. Provenance on seed is `PLATFORM_REFERENCE`, status `Approved`. — [knowledge/store.py](knowledge/store.py) `seed` lines 368–400
- `process.flow` does not read tables. It orders stored activities by `precedes` / `depends_on` and lists `branches_to` / `repeats_to` as loops. The panel prefers `found.data.flow.stages` and falls back to `found.data.process`. — [knowledge/process.py](knowledge/process.py) `flow` lines 96–144; [frontend/src/pages/ontology/FoundationLayers.tsx](frontend/src/pages/ontology/FoundationLayers.tsx) lines 215–216
- The Process panel’s own labels are fixed copy: subtitle “R&D formulation flow”, and the empty state says “Build an ontology with the CPG foundation to load the R&D flow.” — [frontend/src/pages/ontology/FoundationLayers.tsx](frontend/src/pages/ontology/FoundationLayers.tsx) lines 239–240 and 263–265
- `GET /api/onto/{oid}/generate` retrieves trusted Domain and Process for a `repo` argument, assembles them with the built Data ontology, and returns a proposal. The route docstring says “This is a proposal to review - it writes nothing.” The three tabs do not call it. — [api/knowledge_routes.py](api/knowledge_routes.py) `onto_generate` lines 102–122
- `scripts/generate_cpg.py` writes a CSV folder under `data/raw/cpg` so it can be connected like any other source. `scripts/generate_cpg_suite.py` writes `data/raw/cpg_hard_a` and `data/raw/cpg_hard_b` by calling that generator. Neither script writes `knowledge/data/*.json`. — [scripts/generate_cpg.py](scripts/generate_cpg.py) lines 1–8; [scripts/generate_cpg_suite.py](scripts/generate_cpg_suite.py) lines 1–34

### Inferences
- Opening Domain or Process for `cpg_personal_care` the first time copies the shipped JSON into `k_items`. Later opens read those rows. Connecting a CSV produced by `generate_cpg.py` changes which tables `simple.build` profiles. It does not regenerate the JSON or the `k_items` rows.
- The Domain tab’s “concepts” are glossary terms from that seed (Brand, Product, Formula, …). They are not the “things” `propose_concepts` discovered from the connected tables. Those discovered things appear on the Data tab.

### Gaps
- Whether the running database already contains extra Draft concepts from `POST /api/knowledge/foundation/{repo}/ingest` or manual `store.create` was not inspected. The read path would show them, because `foundation_get` returns `store.items` with no status filter.
- `knowledge.repository.available()` globs every `knowledge/data/*.json`, so the stem `cpg_personal_care_process` is also a “shipped” name. The panels drop names ending in `_process`. What `foundation_get` would do if asked for that stem was not executed. `domain._read_seed` would look for `knowledge/data/cpg_personal_care_process.json`, which is the process file, not a domain concepts file.

## Are Domain and Process derived from the connected tables, loaded from a saved ontology version, or filled from a fixed CPG/demo template?

### Takeaway
They are filled from the fixed CPG personal-care JSON, then kept in the governed store. They are not derived from the connected tables and they are not a published snapshot of the ontology the Data tab is showing.

### Cited Findings
- The store’s own description: Data is “built dynamically from the connected data (`ontology/simple.py`)”; Domain and Process are “embedded platform knowledge” “not tied to one customer's tables”, “keyed by a repository name (an industry subdomain such as `cpg_personal_care`), shared across every ontology built for that subdomain.” — [knowledge/store.py](knowledge/store.py) lines 1–13
- `k_items` primary key is `(repo, layer, cid)`. There is no ontology-id column in that schema. `k_versions` is also keyed by `(repo, version)` and holds a snapshot of approved knowledge items. — [knowledge/store.py](knowledge/store.py) `_SCHEMA` lines 66–80; [knowledge/publish.py](knowledge/publish.py) `publish` lines 29–57
- The Domain and Process panels do not call `knowledgeVersions` or pass a version. `foundation_get` reads live `k_items` via `domain.concepts`, `process.activities`, and `process.flow`. — [api/knowledge_routes.py](api/knowledge_routes.py) lines 148–155; [frontend/src/api/client.ts](frontend/src/api/client.ts) `knowledgeFoundation` lines 604–605
- The ontology’s own published version is a different sequence. `_view` puts `reg.versions(graph, ontology_id)` on the Data payload as `version`. That number is not sent to the foundation API. — [ontology/simple.py](ontology/simple.py) `_view` lines 704–713
- Re-seeding does not refresh content from the dataset. `store.seed` skips ids that already exist, including ids a person edited. `ensure_seeded` does nothing when the layer already has any item. — [knowledge/store.py](knowledge/store.py) lines 370–386; [knowledge/domain.py](knowledge/domain.py) lines 60–63; [knowledge/process.py](knowledge/process.py) lines 78–80

### Inferences
- After the CPG seed has been loaded once, every ontology whose Domain/Process panels resolve to repo `cpg_personal_care` shows the same concepts and the same R&D activity spine, including ontologies built from a non-CPG dataset.
- A published knowledge version (`k_versions`) cannot be what the tabs are “stuck” on. The tabs never read it. They read the live rows, which stay put because connect/rebuild never update them.

### Gaps
- No runtime query confirmed that `k_items` for `cpg_personal_care` still matches the JSON. If a person approved edits, the screen would show the edited rows, which would also survive a new dataset connection. That is still the foundation store, not the new tables.

## Is there a separate ontology id, version, or cache that Domain and Process keep using after Data switches source?

### Takeaway
Yes. Domain and Process keep a repository name, not the ontology id. The default name is `cpg_personal_care`. The panels do not follow the Data tab’s ontology id, ontology version, or `simple.view` cache. Two code paths make a newly connected ontology keep displaying that same CPG foundation.

### Cited Findings
- `Workspace` computes `preferredRepo = align.data?.repository ?? null` and passes only that into the panels. Data uses `oid`. — [frontend/src/pages/ontology/SimpleOntology.tsx](frontend/src/pages/ontology/SimpleOntology.tsx) lines 139–143 and 184–194
- Alignment is `GET /api/knowledge/{oid}/alignment`. It reads `meaning` / `knowledge:repository` for that ontology. If the payload has no `name`, it returns `"repository": None` and does not look at tables. If it has a name, it loads that JSON and returns `alignment.align(...)`. — [api/onto_routes.py](api/onto_routes.py) `knowledge_alignment` lines 201–212
- `alignment.align` sets `"repository"` to `repo.subdomain or repo.domain`, not to the file key. For the only shipped repository that is the subdomain `"Formulation Development"`, not `"cpg_personal_care"`. — [knowledge/alignment.py](knowledge/alignment.py) lines 54–61; [knowledge/data/cpg_personal_care.json](knowledge/data/cpg_personal_care.json) lines 2–4
- `useRepo` initializes React state once: `useState(preferred || DEFAULT_REPO)` with `DEFAULT_REPO = 'cpg_personal_care'`. There is no effect that copies a later `preferred` into that state. The active repo is that state if it appears in `options`, otherwise `options[0]`. `options` is `preferred`, then store repos, then shipped JSON stems, then `cpg_personal_care`, with `*_process` names removed. The fetch depends on `[repo, tick]`, not on the ontology id. — [frontend/src/pages/ontology/FoundationLayers.tsx](frontend/src/pages/ontology/FoundationLayers.tsx) lines 14 and 43–55, and the `useAsync` calls at lines 94 and 213
- `knowledge.repository.load` is an `lru_cache` of the shipped JSON used by alignment and by `meaning.enrich`. The Domain/Process GET path reads `k_items` after seeding, not this cache. — [knowledge/repository.py](knowledge/repository.py) `load` lines 142–145
- The in-memory Data cache in `ontology/cache.py` is keyed so that a new ontology id misses. It does not store Domain or Process rows.

### Inferences
- Path that matches the symptom with no error on screen: the new ontology was built with foundation “None”. Alignment returns `repository: null`. The panels therefore request `cpg_personal_care` and show the CPG glossary and R&D spine that the previous ontology’s Domain and Process tabs were already showing. Data shows the new ontology because it uses the new id. This does not require a stale ontology version.
- Second path, also in the code, if the user did pick the CPG foundation: alignment’s `repository` string is `"Formulation Development"`. If the panel mounts only after alignment has loaded, `useState` starts on that string, `options` includes it, and `GET /api/knowledge/foundation/Formulation%20Development` runs. `domain.ensure_seeded` then calls `domain.seed`, which raises `FileNotFoundError` because `knowledge/data/Formulation Development.json` does not exist (`domain._read_seed`). The route turns that into 404, and the panel renders `ErrorState`, not the previous concepts. If the panel mounted earlier, while `preferred` was still null, state stays `cpg_personal_care` and the later alignment value is ignored, so the CPG content remains on screen. Which of these two timings happened on 2 December was not observed.
- The Data-tab cache cannot be why Domain and Process look unchanged. They never read it. A new ontology id is enough for Data to change even with that cache enabled.

### Gaps
- The 2 December UI session was not replayed, so the notes do not establish whether alignment had returned before the Domain panel mounted, or whether the foundation dropdown was “None” or the CPG option.
- The running `k_items` table was not queried, so an extra repository name already stored there is possible. The shipped seed list is only the two JSON files above.

## What would have to be true for Domain and Process to change with a newly connected dataset, based on the current code paths only?

### Takeaway
The new dataset changes Domain and Process only if the panels’ repository key points at `k_items` rows that are different from the ones already on screen. Current connect and rebuild do not create those rows from the new tables. With the files that ship today, every successful panel load that resolves to `cpg_personal_care` shows the same CPG foundation.

### Cited Findings
- Connect stores a repository key only when the request includes one (`create_and_build` lines 506–508). Rebuild does not accept a repository and does not call `domain.seed` or `process.seed` (`onto_rebuild`; `simple.build` has no knowledge.domain/process import).
- The panels change their fetch only when `useRepo`’s `repo` state changes (`useAsync(..., [repo, tick])`). `tick` increments on Refresh and after a status change, which reloads the same repo. Connecting data does not increment it. Navigating to a new ontology remounts `Workspace` (`key={oid}`) but the new panel still initializes from `preferred || 'cpg_personal_care'`.
- A different repo key would load different rows only if `k_items` already has that repo, or if `knowledge/data/{repo}.json` and `knowledge/data/{repo}_process.json` exist so `ensure_seeded` can insert them. The data directory contains only the `cpg_personal_care` pair. `store.seed` will not replace ids that are already stored, so re-opening `cpg_personal_care` after a new dataset still returns the previous concepts and activities.
- `GET /api/onto/{oid}/generate?repo=...` can assemble the new ontology’s Data view with a foundation, but it writes nothing and the tabs do not call it. `meaning.enrich` can attach standard definitions onto the new ontology’s fields when `knowledge:repository` is set; those definitions show up inside the Data ontology, not in the Domain or Process panels.

### Inferences
- For the Domain and Process tabs to show the newly connected dataset, one of the following would already have to be true in this code, and none of them is true for a normal connect:
  1. `simple.build` / `create_and_build` would have to write new `DOMAIN` and `PROCESS` rows (or replace the existing ones) from the new tables before the panels fetch. They do not.
  2. The panels would have to call `api.ontoView(oid)` or `api.ontoGenerate(oid, repo)` and render that instead of `api.knowledgeFoundation`. They do not.
  3. The new ontology’s alignment `repository` would have to be a real store key whose `k_items` differ from `cpg_personal_care`, and `useRepo` would have to adopt that key. Alignment returns a subdomain label (`Formulation Development`) or null, and null forces `cpg_personal_care`. There is no second seed file for another industry.
- Selecting the same CPG foundation on two datasets, or selecting no foundation on both, is sufficient for Domain and Process to look unchanged while Data changes. That follows from the split above. It does not require a stuck ontology version.

### Gaps
- No alternate Domain/Process UI was found under `frontend/src/pages/ontology/` besides `FoundationLayers.tsx`. A screen outside that folder that rendered generated domain content was not searched to exhaustion. The Ontology tool’s Domain and Process tabs are the components cited here.
