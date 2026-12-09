"""Context graph for the Context tool — a visual story around connections.

Knowledge graph: entity —rel→ entity.
Context graph: entity —action→ event/process —result→ entity, with history.
"""

from __future__ import annotations

from knowledge_graph import explore as kg
from knowledge_graph.build import qi
from ontology import simple


def overview(layer, ontology_id: str) -> dict:
    view = simple.view(layer.graph, ontology_id)
    m = kg.model(layer, ontology_id)
    g = layer.graph

    things = list(view.get("things") or [])
    links = list(view.get("links") or [])
    process_links = list(view.get("process_links") or [])
    calculations = list(view.get("calculations") or [])

    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def add_node(nid: str, label: str, kind: str, detail: str = "", question: str = "",
                 weight: int = 1, seed_facts: list | None = None, **extra):
        if nid in nodes:
            nodes[nid]["weight"] = max(int(nodes[nid].get("weight") or 1), weight)
            return
        nodes[nid] = {
            "id": nid,
            "label": label,
            "kind": kind,
            "detail": detail,
            "question": question,
            "weight": weight,
            "seed_facts": list(seed_facts or []),
            **extra,
        }

    def add_edge(src: str, tgt: str, label: str, kind: str = "context"):
        if src not in nodes or tgt not in nodes or src == tgt:
            return
        edges.append({"source": src, "target": tgt, "label": label, "kind": kind})

    # Entities (keep the row readable in the diagram)
    ranked = sorted(things, key=lambda t: -int(t.get("records") or 0))
    for t in ranked[:10]:
        nrec = int(t.get("records") or 0)
        add_node(
            t["key"], t["name"], "entity",
            detail=f"{nrec} records",
            question=f"How many {t['name']} records are there?",
            weight=max(1, nrec),
            thing=t["name"],
            value=nrec,
            seed_facts=[{
                "text": f"There are {nrec} {t['name']} records in the connected data.",
                "kind": "number", "source": "context graph", "citation": f"entity:{t['key']}",
            }],
        )

    key_by_name = {t["name"]: t["key"] for t in things}

    # Process story: entity —action→ event/activity
    for i, pl in enumerate(process_links[:16]):
        thing_key = pl.get("thing_key") or key_by_name.get(pl.get("thing"))
        if not thing_key:
            continue
        if thing_key not in nodes:
            add_node(thing_key, pl.get("thing") or thing_key, "entity")
        act_id = f"proc:{pl.get('activity_id') or pl.get('activity_name') or i}"
        act_label = pl.get("activity_name") or pl.get("stage") or "Process"
        add_node(
            act_id, act_label, "event",
            detail=pl.get("stage") or "process stage",
            question=f"How is {pl.get('thing')} involved in {act_label}?",
            weight=4,
            seed_facts=[{
                "text": f"{pl.get('thing')} participates in process stage "
                        f"{act_label}" + (f" ({pl.get('stage')})." if pl.get("stage") else "."),
                "kind": "process", "source": "context graph", "citation": act_id,
            }],
        )
        pred = (pl.get("predicate") or "uses").replace("_", " ")
        action_id = f"act:{thing_key}:{pred}:{i}"
        add_node(
            action_id, pred, "action",
            detail=f"{pl.get('thing')} → {act_label}",
            question=f"How does {pl.get('thing')} {pred} {act_label}?",
            weight=2,
            seed_facts=[{
                "text": f"{pl.get('thing')} {pred} {act_label}.",
                "kind": "link", "source": "context graph", "citation": action_id,
            }],
        )
        add_edge(thing_key, action_id, "does", kind="context")
        add_edge(action_id, act_id, "leads to", kind="context")

    # Relation stories: A —action(verb)→ B (only when both ends are on the diagram)
    for i, link in enumerate(links[:10]):
        a = key_by_name.get(link.get("from_thing"))
        b = key_by_name.get(link.get("to_thing"))
        if not a or not b or a not in nodes or b not in nodes:
            continue
        verb = (link.get("verb") or "related").replace("_", " ")
        action_id = f"rel:{link.get('key') or i}"
        proved = "proved by the data" if link.get("data_proved") else "declared on the ontology"
        link_label = (link.get("label")
                      or f"{link.get('from_thing')} {verb} {link.get('to_thing')}").rstrip(".")
        frm = str(link.get("from") or "").rsplit(".", 1)[-1]
        to = str(link.get("to") or "").rsplit(".", 1)[-1]
        via = f" Columns: {link.get('from_thing')}.{frm} → {link.get('to_thing')}.{to}." if frm and to else ""
        add_node(
            action_id, verb, "action",
            detail=f"{link.get('from_thing')} → {link.get('to_thing')}",
            question=f"How is {link.get('from_thing')} connected to {link.get('to_thing')}?",
            weight=3 if link.get("data_proved") else 2,
            seed_facts=[{
                "text": f"{link_label} ({proved}).{via}",
                "kind": "link", "source": "context graph",
                "citation": f"link:{link.get('key') or i}",
            }],
        )
        add_edge(a, action_id, "", kind="context")
        add_edge(action_id, b, "", kind="context")

    # Certified measures as result nodes hung off their thing
    for i, calc in enumerate(calculations[:10]):
        if calc.get("status") not in ("certified", "draft") and not calc.get("validated"):
            continue
        thing_key = calc.get("thing_key") or key_by_name.get(calc.get("thing"))
        if not thing_key or thing_key not in nodes:
            continue
        rid = f"res:{calc.get('key') or calc.get('name') or i}"
        add_node(
            rid, calc.get("name") or "Measure", "result",
            detail=f"{calc.get('status')}: {calc.get('expression') or ''}"[:120],
            question=f"Explain {calc.get('name')} and its provenance.",
            weight=3,
        )
        add_edge(thing_key, rid, "measured by", kind="context")

    # Time spine: month events linked to the main dated entity
    for s in (m.get("sets") or {}).values():
        date = next((f for f in s.get("fields") or [] if f.get("role") == "date"), None)
        if not date:
            continue
        thing_key = key_by_name.get(s.get("thing")) or next(
            (t["key"] for t in things if t["name"] == s.get("thing")), None)
        if not thing_key or thing_key not in nodes:
            break
        try:
            rows = g.sql(f"""
                SELECT strftime(date_trunc('month', TRY_CAST({qi(date['column'])} AS TIMESTAMP)), '%Y-%m') AS m,
                       count(*) FROM {s['ref']}
                WHERE {qi(date['column'])} IS NOT NULL
                GROUP BY 1 HAVING m IS NOT NULL ORDER BY 1 DESC LIMIT 5""")
        except Exception:
            break
        prev = None
        for r in reversed(rows):
            period, count = str(r[0]), int(r[1])
            eid = f"time:{s['member']}:{period}"
            thing_name = s["thing"]
            add_node(
                eid, period, "event",
                detail=f"{count} {thing_name} records",
                question=f"How many {thing_name} records are there in {period}?",
                weight=max(1, count),
                thing=thing_name,
                period=period,
                value=count,
                seed_facts=[{
                    "text": f"In {period} there were {count} {thing_name} records "
                            f"(counted from the {date.get('label') or 'date'} field).",
                    "kind": "number", "source": "context graph", "citation": f"event:{eid}",
                }],
            )
            add_edge(thing_key, eid, "in", kind="history")
            if prev:
                add_edge(prev, eid, "then", kind="history")
            prev = eid
        break

    node_list = list(nodes.values())
    questions = _questions(view.get("name") or "this data", node_list, edges)

    return {
        "ontology": {"id": view["id"], "name": view["name"]},
        "summary": {
            "entities": sum(1 for n in node_list if n["kind"] == "entity"),
            "events": sum(1 for n in node_list if n["kind"] == "event"),
            "actions": sum(1 for n in node_list if n["kind"] == "action"),
            "results": sum(1 for n in node_list if n["kind"] == "result"),
            "links": len(edges),
        },
        "nodes": node_list,
        "links": edges,
        "questions": questions,
    }


def _questions(name: str, nodes: list[dict], edges: list[dict]) -> list[str]:
    qs = [
        f"Walk the context graph for {name}: what happened around the main entities?",
        "Which actions and events sit around the proved connections?",
    ]
    for n in nodes:
        if n["kind"] in ("event", "action") and n.get("question"):
            qs.append(n["question"])
        if len(qs) >= 6:
            break
    entities = [n for n in nodes if n["kind"] == "entity"]
    if entities:
        qs.append(f"Give a short status on {entities[0]['label']} with what happened around it.")
    return list(dict.fromkeys(q for q in qs if q))[:6]
