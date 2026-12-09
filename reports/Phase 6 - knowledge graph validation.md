# Phase 6 — CPG Knowledge Graph (polish) completion report

*The knowledge graph itself was built earlier (globes, record cards, traversal,
multi-hop, exports). This phase adds the polish the plan asked for: a graph
**validation report** that proves every edge joins real records, and surfaces
**duplicate / unresolved identity** — keeping schema-level and record-level
relationships distinct.*

---

## What shipped

| Piece | File | What it does |
|---|---|---|
| Graph validation report | `knowledge_graph/validate.py` | `validate_graph()` measures, per edge, how many child rows actually find their parent (orphans = references to records that don't exist), and checks each thing's identifier for duplicates. Returns edges, identities, issues and a summary. |
| API | `api/kg_routes.py` | `GET /api/kg/{oid}/validate`. |

## Schema-level vs record-level (kept distinct)

Each edge reports **both**:

- `declared` — schema level: the foreign key was declared in the schema/metadata;
- `match_pct` / `sound` / `orphans` — record level: whether the rows actually
  join. A declared FK whose rows don't all join is **not** silently treated as a
  confirmed record-level link.

## What it surfaces

| Finding | Meaning |
|---|---|
| `orphan_edge` | child records point at a parent that does not exist (unresolved identity) |
| `duplicate_identity` | a thing's identifier repeats across records ("same thing, or two?") |

The summary gives `edges`, `edges_sound`, `edges_with_orphans`,
`unresolved_references`, `identities_checked`, `identities_unique`,
`identities_with_duplicates`, and an overall `ok`. A synthetic row-id
(`__row`) is never identity-checked (it's unique by construction).

## Tests (all green — 7)

`tests/integration/test_kg_validate.py`: a clean graph is sound; every edge
reports schema + record level; orphan edges reported with an example and
`ok=False`; duplicate identity detected (with example) and unique identity
passes; synthetic keys skipped; the HTTP endpoint returns the report.

## API surface

```
GET /api/kg/{oid}/validate     edges, identities, issues, summary
```

## Next (Phase 7)

End-to-end & hardening: one guided flow (scope → reference → documents → data →
generate → review → approve → publish → graph → explore), full test pass,
**tenant isolation** of customer knowledge, and the deferred items
(the Phase 5 review UI and the 8 `test_ask` fixes).
