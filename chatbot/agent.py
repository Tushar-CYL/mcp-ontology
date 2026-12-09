"""LangGraph multi-layer chatbot using the project's EYQ model API."""

from __future__ import annotations

import json
import re
from typing import Any, TypedDict

from chatbot.memory import ChatMemory
from chatbot.retrieve import gather
from chatbot.schema import ChatAnswer, LayerHit, Section
from chatbot.sql_safe import try_run_ontology_sql


class ChatState(TypedDict, total=False):
    ontology_id: str
    question: str
    pack: dict
    history: list
    sql_result: dict
    draft: dict
    answer: dict


SYSTEM = """You are Strata, an enterprise data assistant.
Answer ONLY from the evidence JSON (ontology, knowledge graph, semantic metrics, context, sql_result).
Write like a strong ChatGPT answer: direct, structured, useful. No catalogue dumps.

Banned UI wording (never put these in headline, explanation, section titles, or bullets):
- "business term", "business terms", "catalogue only", "no Semantic", "no Context"

Rules:
1. Answer THIS question only. Use prior turns only when they clearly continue the same ask.
2. headline = short title that answers the question (not a term label).
3. explanation = 2–4 plain sentences that give the answer first.
4. sections = 3–5 question-specific parts. Prefer titles like:
   "Direct answer", "Definition & scope", "How it connects", "Numbers & evidence", "What to do next".
   Put the real meaning, fields, links, and counts INSIDE those sections — never a section named
   "Business terms involved" or a list of raw term catalogue notes.
5. Use every useful layer that is present. Silently skip missing layers.
6. Never invent metrics, tables, or numbers.
7. If sql_result has rows, put those numbers in the opening and in "Numbers & evidence".
8. Reply with ONE JSON object only:
{
  "headline": "string",
  "explanation": "2–4 sentence opening answer",
  "sections": [{"title": "...", "summary": "one line", "bullets": ["..."]}],
  "things": ["entity names used internally"],
  "detail": "one short supporting line",
  "confidence": "high|medium|low",
  "want_table": false,
  "want_sql": false,
  "want_chart": false
}
want_* may be true ONLY when sql_result actually has data / sql to show.
"""


def _llm_json(client, messages: list[dict], max_tokens: int = 1400) -> dict:
    from agent.llm import extract_json_object
    raw = client.complete(messages, max_tokens=max_tokens)
    return extract_json_object(raw)


_BAD_TITLE = re.compile(r"(?i)\bbusiness\s+terms?\b|\bcatalogue\s+only\b")


def _clean_title(title: str) -> str | None:
    t = (title or "").strip()
    if not t or _BAD_TITLE.search(t):
        return None
    return t


def _clean_text(text: str) -> str:
    out = (text or "").strip()
    out = re.sub(r"(?i)\bas a business term\b", "", out)
    out = re.sub(r"(?i)\bbusiness terms?\b", "concepts", out)
    out = re.sub(r"(?i)no semantic.*?rules\.?", "", out)
    out = re.sub(r"(?i)catalogue only[^.]*\.?", "", out)
    return re.sub(r"\s{2,}", " ", out).strip(" -–—")


def _fallback_answer(pack: dict, sql_result: dict, question: str) -> ChatAnswer:
    ont = pack.get("ontology") or {}
    terms = ont.get("terms") or []
    names = [t.get("name") for t in terms if t.get("name")]
    sections: list[Section] = []

    if terms:
        bullets = []
        for t in terms[:6]:
            desc = _clean_text(t.get("description") or "No definition yet.")
            rec = t.get("records")
            bit = f"{t.get('name')}: {desc}"
            if isinstance(rec, int):
                bit += f" ({rec:,} records)"
            bullets.append(bit)
        focus = names[0] if names else "this topic"
        sections.append(Section(
            title="Definition & scope",
            summary=f"What “{focus}” covers in the published model.",
            bullets=bullets,
        ))

    links = ont.get("links") or []
    if links:
        sections.append(Section(
            title="How it connects",
            summary=f"{len(links)} published relationship(s).",
            bullets=[f"{l.get('from')} → {l.get('to')}" + (f" ({l.get('label')})" if l.get("label") else "")
                     for l in links[:8]],
        ))

    sem = pack.get("semantic") or {}
    cert = sem.get("certified") or []
    prop = sem.get("proposed") or []
    if cert or prop:
        sections.append(Section(
            title="Numbers & evidence",
            summary=f"{len(cert)} certified · {len(prop)} proposed measure(s).",
            bullets=[f"{c.get('title')} = {c.get('value')}" if c.get("value") is not None else str(c.get("title"))
                     for c in (cert + prop)[:8]],
        ))

    kg = pack.get("knowledge_graph") or {}
    if kg.get("connections"):
        sections.append(Section(
            title="Related in the graph",
            summary=f"{len(kg['connections'])} related connection(s).",
            bullets=[(c.get("text") or f"{c.get('from')} → {c.get('to')}") for c in kg["connections"][:6]],
        ))

    if sql_result.get("rows") and sql_result.get("columns"):
        sections.append(Section(
            title="Query result",
            summary=f"{len(sql_result['rows'])} row(s) returned.",
            bullets=[", ".join(f"{sql_result['columns'][i]}={row[i]}"
                               for i in range(min(len(sql_result['columns']), len(row))))
                     for row in sql_result["rows"][:5]],
        ))

    sections.append(Section(
        title="What to do next",
        summary="Useful follow-ups from this data.",
        bullets=[
            f"Explain {(names[0] if names else 'the main concept')}: meaning, fields, links, and records.",
            "Show the strongest related counts or certified metrics.",
            "Which relationships matter most for this question?",
        ],
    ))

    focus = names[0] if names else "Answer"
    if sql_result.get("rows") and sql_result.get("columns"):
        opening = (
            f"Here is the direct result for “{(question or '')[:120]}”, "
            f"with {len(sql_result['rows'])} row(s) from your data."
        )
        headline = "Result"
    elif names:
        opening = (
            f"{focus} is the best match for “{(question or '')[:120]}”. "
            f"Below: definition, connections, and evidence from the published layers."
        )
        headline = focus
    else:
        opening = f"Here is what the published layers show for “{(question or '')[:120]}”."
        headline = "Answer"

    has_table = bool(sql_result.get("columns") and sql_result.get("rows"))
    has_sql = bool(sql_result.get("sql"))
    return ChatAnswer(
        headline=headline,
        explanation=opening.strip(),
        sections=sections,
        things=names,
        layers_used=[LayerHit(**l) for l in (pack.get("layers_used") or [])],
        sql=sql_result.get("sql"),
        columns=sql_result.get("columns") or [],
        rows=sql_result.get("rows") or [],
        detail="Grounded in ontology, graph, semantic, and context evidence",
        confidence="high" if terms else "medium",
        answerable=bool(terms or has_table or cert),
        answer_source="layers",
        mode="query" if has_table else "explain",
        offers={"table": has_table, "sql": has_sql, "chart": has_table},
    )


def _relevant_history(question: str, history: list, limit: int = 2) -> list:
    """Keep short memory only when prior turns share content words with this ask."""
    q_words = {w for w in re.findall(r"[a-z0-9]+", (question or "").lower()) if len(w) > 3}
    if not q_words or not history:
        return []
    kept = []
    for h in history[-6:]:
        text = str(h.get("content") or "").lower()
        hits = sum(1 for w in q_words if w in text)
        if hits >= 2:
            kept.append(h)
    return kept[-limit:]


def _compose(client, question: str, pack: dict, sql_result: dict, history: list) -> ChatAnswer:
    evidence = {
        "question": question,
        "ontology": pack.get("ontology"),
        "knowledge_graph": pack.get("knowledge_graph"),
        "semantic": pack.get("semantic"),
        "context": pack.get("context"),
        "sql_result": {
            "sql": sql_result.get("sql"),
            "columns": sql_result.get("columns"),
            "rows": (sql_result.get("rows") or [])[:12],
            "error": sql_result.get("error"),
        },
    }
    messages = [{"role": "system", "content": SYSTEM}]
    for h in _relevant_history(question, history):
        messages.append(h)
    messages.append({
        "role": "user",
        "content": "Evidence JSON:\n" + json.dumps(evidence, default=str)[:14000],
    })
    use_ai = client is not None and not getattr(client, "mock", True)
    if not use_ai:
        return _fallback_answer(pack, sql_result, question)
    try:
        data = _llm_json(client, messages, max_tokens=1600)
    except Exception:  # noqa: BLE001
        return _fallback_answer(pack, sql_result, question)

    sections = []
    for s in data.get("sections") or []:
        if not isinstance(s, dict):
            continue
        title = _clean_title(str(s.get("title") or ""))
        if not title:
            continue
        bullets = [_clean_text(str(b)) for b in (s.get("bullets") or []) if str(b).strip()]
        bullets = [b for b in bullets if b]
        sections.append(Section(
            title=title,
            summary=_clean_text(str(s.get("summary") or "")),
            bullets=bullets,
        ))
    has_table = bool(sql_result.get("columns") and sql_result.get("rows"))
    has_sql = bool(sql_result.get("sql"))
    want_table = bool(data.get("want_table")) and has_table
    want_sql = bool(data.get("want_sql")) and has_sql
    want_chart = bool(data.get("want_chart")) and has_table
    # Always allow opt-in when artifacts exist — UI still waits for user click.
    if has_table:
        want_table = True
        want_chart = True
    if has_sql:
        want_sql = True

    explanation = _clean_text(str(data.get("explanation") or ""))
    if not explanation:
        explanation = _fallback_answer(pack, sql_result, question).explanation

    things = [str(t) for t in (data.get("things") or pack.get("thing_names") or []) if t]
    conf = str(data.get("confidence") or "medium").lower()
    if conf not in ("high", "medium", "low"):
        conf = "medium"

    headline = _clean_text(str(data.get("headline") or "")) or (things[0] if things else "Answer")
    detail = _clean_text(str(data.get("detail") or "")) or "Grounded in ontology, graph, semantic, and context"

    return ChatAnswer(
        headline=headline,
        explanation=explanation,
        sections=sections or _fallback_answer(pack, sql_result, question).sections,
        things=things,
        layers_used=[LayerHit(**l) for l in (pack.get("layers_used") or [])],
        sql=sql_result.get("sql") if want_sql or has_sql else None,
        columns=sql_result.get("columns") or [] if has_table else [],
        rows=sql_result.get("rows") or [] if has_table else [],
        detail=detail,
        confidence=conf,  # type: ignore[arg-type]
        answerable=True,
        answer_source="layers",
        mode="query" if has_table else "explain",
        offers={"table": want_table, "sql": want_sql, "chart": want_chart},
    )


def _postgres_checkpointer():
    """LangGraph short-term checkpointer on PostgreSQL (falls back to None)."""
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from chatbot.db import database_url, ensure_database
        ensure_database()
        # From-connstring context manager keeps a pool for the checkpointer.
        cm = PostgresSaver.from_conn_string(database_url())
        saver = cm.__enter__()
        saver.setup()
        return saver, cm
    except Exception:  # noqa: BLE001
        return None, None


def answer(layer, ontology_id: str, question: str, client=None, version: int | None = None,
           max_rows: int = 50, *, user_key: str = "anonymous",
           session_id: str | None = None) -> dict:
    """Run the multi-layer chatbot and return an OntoAsk-compatible payload."""
    question = str(question or "").strip()
    if not question:
        raise ValueError("ask a question")
    if len(question) > 2000:
        raise ValueError("keep the question under 2,000 characters")
    max_rows = max(1, min(int(max_rows or 50), 500))

    try:
        mem = ChatMemory(user_key=user_key)
        sid = mem.ensure_session(ontology_id, session_id)
        history = mem.as_messages(ontology_id, limit=6, session_id=sid)
        long_mem = mem.recall(ontology_id, question, limit=4)
    except Exception:  # noqa: BLE001 - chat still answers if the memory store is down
        mem = None
        sid = session_id or "local"
        history = []
        long_mem = []
    pack = gather(layer, ontology_id, question)
    if long_mem:
        pack = {
            **pack,
            "long_term_memory": [
                {"kind": r.get("kind"), "content": r.get("content")} for r in long_mem
            ],
        }
    sql_result = try_run_ontology_sql(layer, ontology_id, question, client, max_rows=max_rows)

    from langgraph.graph import END, StateGraph

    def n_memory(state: ChatState) -> ChatState:
        return {**state, "history": history}

    def n_gather(state: ChatState) -> ChatState:
        return {**state, "pack": pack, "sql_result": sql_result}

    def n_compose(state: ChatState) -> ChatState:
        ans = _compose(client, state["question"], state.get("pack") or {},
                       state.get("sql_result") or {}, state.get("history") or [])
        return {**state, "answer": ans.to_api(
            ontology_id=ontology_id, question=question,
            version=(pack.get("ontology") or {}).get("version") if pack else version,
        )}

    g = StateGraph(ChatState)
    g.add_node("memory", n_memory)
    g.add_node("gather", n_gather)
    g.add_node("compose", n_compose)
    g.set_entry_point("memory")
    g.add_edge("memory", "gather")
    g.add_edge("gather", "compose")
    g.add_edge("compose", END)

    # Checkpoint setup opens Postgres and runs DDL on every question.
    # That blocked Chat with Data on "Checking...". Resume support belongs
    # on the v2 supervisor, not this request path.
    checkpointer, cp_cm = None, None
    try:
        app = g.compile()
        payload = {"ontology_id": ontology_id, "question": question}
        if checkpointer:
            final = app.invoke(
                payload,
                config={"configurable": {"thread_id": f"{ontology_id}:{sid}"}},
            )
        else:
            final = app.invoke(payload)
    finally:
        if cp_cm is not None:
            try:
                cp_cm.__exit__(None, None, None)
            except Exception:  # noqa: BLE001
                pass

    out = final.get("answer") or ChatAnswer().to_api(ontology_id=ontology_id, question=question)
    out["session_id"] = sid

    try:
        mem.add(ontology_id, "user", question, session_id=sid)
        mem.add(
            ontology_id, "assistant",
            out.get("explanation") or out.get("headline") or "",
            meta={"things": out.get("things"), "layers": out.get("layers_used")},
            session_id=sid,
        )
        # Persist a compact long-term crumb for recurring business terms.
        things = out.get("things") or []
        if things:
            mem.remember(
                ontology_id,
                f"Discussed {', '.join(things[:5])}: {(out.get('headline') or '')[:160]}",
                kind="conversation",
                meta={"things": things[:8]},
            )
        mem.audit("chat_answer", ontology_id, {
            "session_id": sid,
            "answerable": out.get("answerable"),
            "layers": out.get("layers_used"),
            "offers": out.get("offers"),
        })
    except Exception:  # noqa: BLE001
        pass
    return out
