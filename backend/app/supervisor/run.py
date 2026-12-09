"""Run one chat turn and yield typed events. The old /api/chat route is not used here."""

from __future__ import annotations

import uuid
from typing import Iterator

from backend.app import config
from backend.app.memory import store as memory
from backend.app.mcp import context as scope
from backend.app.supervisor.agents import (
    context_agent, knowledge_graph_agent, ontology_agent, present, semantic_agent,
)
from backend.app.supervisor.narrate import narrate
from backend.app.supervisor.policies import classify_intent, numbers_bound

_BLUEPRINTS = {
    "formula": "weekly_formula_review",
    "batch": "batch_disposition_review",
    "quality": "quality_check_review",
    "trial": "trial_outcome_review",
    "ingredient": "formula_ingredient_review",
}


_FOLLOWUP = (" this", " it", " that", " these", " those", " above", " same",
             " for this", " of it", " them")


def _is_followup(question: str) -> bool:
    """One that points back at the previous subject ('chart this', 'certify it',
    'and by status'). A referent word is required, so a real question like
    'formula count by status' is never treated as a follow-up."""
    q = f" {(question or '').lower().strip()} "
    return any(ref in q for ref in _FOLLOWUP)


def _carry_subject(layer, ontology_id: str, prior: list[dict]) -> str | None:
    """The metric most recently discussed, to resolve a follow-up ('this')."""
    from backend.app.mcp.servers import call_tool
    recent = " ".join(t.get("content") or "" for t in prior[-4:])
    tokens = scope.bind(layer, ontology_id)
    try:
        card = (call_tool("semantic", "find_metric", {"question": recent}).get("data") or {}).get("metric")
    finally:
        scope.reset(tokens)
    return card.get("title") if card else None


def _blueprint(question: str) -> str | None:
    q = (question or "").lower()
    if not any(w in q for w in ("report", "weekly", "brief", "review")):
        return None
    for word, blueprint in _BLUEPRINTS.items():
        if word in q:
            return blueprint
    return "weekly_formula_review"


def _phrase(rows: list[dict], label: str | None) -> str:
    if not rows:
        return "No measured rows were returned."
    if len(rows) == 1 and "value" in rows[0] and "dim" not in rows[0]:
        return f"{label or 'The count'} is {int(rows[0]['value']):,}."
    bits = []
    for row in rows[:8]:
        if "dim" in row and "value" in row:
            bits.append(f"{row['dim']}: {int(row['value']):,}")
    return "Measured split — " + "; ".join(bits) + "."


def iter_events(layer, ontology_id: str, question: str, *, role: str = "manager",
                user_id: str = "anonymous", layers_only: bool = False) -> Iterator[dict]:
    """Stream one chat turn. ``layers_only`` is the 3-layer chat (Ontology +
    Semantic + Context): it answers from the layers and never builds a report —
    reports belong to the main Chat with Data."""
    trace_id = uuid.uuid4().hex
    tokens = scope.bind(layer, ontology_id)
    try:
        yield {"type": "trace", "trace_id": trace_id, "mode": "layers" if layers_only else "data"}
        intent = classify_intent(question)
        if layers_only and intent == "report":
            intent = "metric_lookup"           # the layers chat does not build reports
        yield {"type": "intent", "intent": intent}

        prior = memory.recall(user_id, ontology_id, k=5) if config.CHAT_MEMORY else []
        if prior:
            yield {"type": "memory", "turns": len(prior)}

        related = []
        if config.CHAT_RAG and intent not in ("out_of_scope",):
            try:
                from backend.app.rag.index import search as rag_search
                related = rag_search(question, k=3)
            except Exception:  # noqa: BLE001 - retrieval is best-effort
                related = []
            if related:
                yield {"type": "retrieval", "concepts": [r["term"] for r in related]}

        if intent == "out_of_scope":
            yield {"type": "presentation", "surface": "refuse"}
            refusal = "That is outside Chat with Data. Ask for a count, a breakdown, or a report."
            yield {"type": "text.delta", "text": refusal}
            yield {"type": "text.done", "citations": []}
            if config.CHAT_MEMORY:
                memory.record(user_id, ontology_id, role=role, question=question, answer=refusal)
            return

        # Follow-up carry: "chart this", "certify it", a short reply — add the
        # subject (a metric) from the recent turns so the layers resolve it,
        # without dragging the previous intent words ("certify") along.
        q = question
        if prior and _is_followup(question):
            subject = _carry_subject(layer, ontology_id, prior)
            if subject and subject.lower() not in question.lower():
                q = f"{question} {subject}"

        yield {"type": "layer.start", "layer": "context"}
        context = context_agent(layer, ontology_id, user_id, role, question=q, intent=intent)
        yield {"type": "layer.done", "layer": "context", "latency_ms": 1}
        entitlements = (context["data"].get("entitlements") or {"tenant": "default", "role": role})
        context_pack = (context["data"] or {}).get("pack")

        yield {"type": "layer.start", "layer": "ontology"}
        ontology = ontology_agent(layer, ontology_id, q, intent)
        yield {"type": "layer.done", "layer": "ontology", "latency_ms": 1}

        onto_data = ontology["data"] or {}
        label = onto_data.get("label")
        catalogue = onto_data if onto_data.get("catalogue") else None
        links = onto_data.get("links") or []

        yield {"type": "layer.start", "layer": "kg"}
        graph = knowledge_graph_agent(
            layer, ontology_id, q, label, catalogue=catalogue, links=links,
        )
        yield {"type": "layer.done", "layer": "kg", "latency_ms": 1}

        yield {"type": "layer.start", "layer": "semantic"}
        semantic = semantic_agent(layer, ontology_id, q, label, intent, entitlements)
        yield {"type": "layer.done", "layer": "semantic", "latency_ms": 1}

        rows = semantic["data"]["rows"]
        sql_hash = semantic["data"]["sql_hash"]
        grouped = semantic["data"]["grouped"]
        metric_card = semantic["data"].get("card")
        ambiguous = not label and not metric_card and intent not in ("report", "catalogue", "context_walk")
        # Predefined blueprint reports are retired: a chat question never
        # auto-generates a full report. Full reports come from the Report builder
        # (POST /api/reports/generate). A "report" question answers the data and
        # suggests opening the builder.
        blueprint_id = None
        if intent == "report" and not layers_only:
            yield {"type": "report.suggestion",
                   "text": "Open the Report builder to generate a full report from this."}
        # A metric value asked as "what is X" (explain, no concept) presents as a
        # measured answer, not a concept brief.
        pintent = "metric_lookup" if (intent == "explain" and rows and not label) else intent
        surface, phrased, sections = present(
            pintent, label=label, rows=rows, grouped=grouped,
            ambiguous=ambiguous, blueprint_id=blueprint_id, role=role,
            catalogue=catalogue, ontology=onto_data, graph=graph.get("data") or {},
            context_pack=context_pack, metric_card=metric_card,
            measured=semantic["data"].get("title"),
        )
        # A picture only when asked for ("chart", "graph", "pie", "visualize"...);
        # otherwise a breakdown is a structured table. Asked for -> a chart even
        # for a long breakdown (the chart type then suits its size).
        from backend.app.supervisor.charts import wants_chart
        asked_chart = wants_chart(question)
        if surface == "chart" and not asked_chart:
            surface = "table"
        elif surface == "table" and asked_chart and grouped and rows:
            surface = "chart"
        headline = (
            (metric_card or {}).get("title")
            or semantic["data"].get("title")          # the executed metric's real title
            or (context_pack or {}).get("headline")
            or label
            or ("Concepts" if catalogue else "Answer")
        )
        yield {"type": "presentation", "surface": surface, "headline": headline}
        if sections:
            yield {"type": "answer.sections", "sections": sections}
        if intent == "context_walk" and context_pack:
            if context_pack.get("columns") and context_pack.get("rows"):
                yield {
                    "type": "artifact.ready",
                    "kind": "table",
                    "payload": {
                        "columns": context_pack["columns"],
                        "rows": context_pack["rows"],
                        "sql_hash": None,
                    },
                }

        if surface == "report" and blueprint_id:
            from backend.app.reports.service import create_report
            report = create_report(blueprint_id, role=role, created_by=user_id, trace_id=trace_id)
            for section in report.get("sections") or []:
                yield {"type": "report.section.ready", "report_id": report["id"], "section_id": section["section_id"]}
            yield {"type": "report.version", "report_id": report["id"], "version": report["version"]}
            text = report.get("summary") or "The report is in the report section."
        else:
            text = phrased
            # A single measured value: use the semantic finding ("Total Target
            # Value: 10,086,245.") — it carries the metric's real title, not the
            # concept the question happened to resolve to.
            if rows and not grouped and semantic["finding"]:
                text = semantic["finding"]
            if intent == "catalogue" and catalogue:
                artifact_rows = []
                for item in catalogue.get("concepts") or []:
                    artifact_rows.append([
                        item.get("label"),
                        (item.get("description") or "")[:160],
                        item.get("fields"),
                        item.get("links"),
                        item.get("records"),
                    ])
                if artifact_rows:
                    yield {
                        "type": "artifact.ready",
                        "kind": "table",
                        "payload": {
                            "columns": ["Term", "Meaning", "Fields", "Links", "Records"],
                            "rows": artifact_rows,
                            "sql_hash": None,
                        },
                    }
            elif intent == "explain" and (onto_data.get("field_rows") or []):
                field_rows = [
                    [f.get("name"), f.get("meaning") or "", f.get("role") or ""]
                    for f in onto_data.get("field_rows") or []
                ]
                yield {
                    "type": "artifact.ready",
                    "kind": "table",
                    "payload": {
                        "columns": ["Field", "Meaning", "Role"],
                        "rows": field_rows,
                        "sql_hash": None,
                    },
                }
            else:
                if rows:
                    bound, _bad = numbers_bound(text, rows)
                    if not bound:
                        text = _phrase(rows, label)
                    art_kind = surface if surface in ("kpi", "chart", "table") else "table"
                    cols = list(rows[0].keys())
                    row_lists = [list(r.values()) for r in rows]
                    # Business headers, not the query's internal dim/value.
                    nice = {"dim": (semantic["data"].get("dimension") or "group")
                            .replace("_", " ").capitalize(),
                            "value": semantic["data"].get("title") or "Value"}
                    cols = [nice.get(c, c) for c in cols]
                    payload = {"columns": cols, "rows": row_lists, "sql_hash": sql_hash,
                               "sql": semantic["data"].get("sql")}
                    if art_kind in ("chart", "kpi"):
                        from backend.app.supervisor.charts import echarts_spec
                        spec = echarts_spec(cols, row_lists, kind=art_kind, title=label,
                                            question=question)
                        if spec:
                            payload["echarts"] = spec
                    yield {"type": "artifact.ready", "kind": art_kind, "payload": payload}
        # Reason over the gathered evidence and answer in business language.
        # The model may only use numbers already in the facts; otherwise the
        # template answer above is kept. No live model -> no change.
        if config.CHAT_LLM and surface != "report":
            facts = {
                "intent": intent,
                "concept": label,
                "definition": onto_data.get("description"),
                "records": onto_data.get("records"),
                "fields": onto_data.get("fields"),
                "links": links[:8],
                "rows": rows[:20],
                "metric": metric_card,
                "context": ({"headline": (context_pack or {}).get("headline"),
                             "explanation": (context_pack or {}).get("explanation")}
                            if context_pack else None),
                "related_concepts": related or None,
            }
            narrated = narrate(question=question, facts=facts, memory_turns=prior)
            if narrated:
                text = narrated

        citations = [{"sql_hash": sql_hash}] if sql_hash else []
        yield {"type": "text.delta", "text": text}
        yield {"type": "text.done", "citations": citations}
        if config.CHAT_MEMORY:
            memory.record(user_id, ontology_id, role=role, question=question, answer=text)
        _audit(trace_id, question, intent, sql_hash, len(rows), surface)
    finally:
        scope.reset(tokens)


def _audit(trace_id, question, intent, sql_hash, row_count, presentation) -> None:
    try:
        from backend.app.db.engine import connect
        with connect() as con:
            con.execute(
                """
                INSERT INTO audit.query_log
                    (tenant_id, trace_id, question, intent, sql_hash, row_count, presentation)
                VALUES ('default', %s, %s, %s, %s, %s, %s)
                """,
                [trace_id, (question or "")[:500], intent, sql_hash, row_count, presentation],
            )
            con.commit()
    except Exception:
        return
