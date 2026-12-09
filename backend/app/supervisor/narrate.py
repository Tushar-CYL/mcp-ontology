"""LLM business narrative for a Chat-with-Data answer, bound to the facts.

The supervisor gathers evidence from the four layers (the "research"); this is
the "reason, then answer in business language" step. The model writes prose
only — **every number it uses must already appear in the gathered facts**, or
the narrative is rejected and the deterministic template answer is kept. Recent
conversation memory is included so a follow-up question reads in context.

With no live model configured (mock mode) ``narrate`` returns ``None``, so the
behaviour is unchanged until a real model is wired in.
"""

from __future__ import annotations

import json

from agent.llm import EYQClient, extract_json_object
from backend.app.memory.store import as_prompt
from backend.app.supervisor.policies import _nums

_SYSTEM = (
    "You are Strata's Chat with Data analyst for a consumer-goods (CPG) company. "
    "Answer the user's question in 1-3 plain business sentences a manager can act on. "
    "Use ONLY the numbers that appear in FACTS_JSON — never invent, estimate or "
    "compute a number. If the facts do not answer the question, say briefly what is "
    "available instead. Do not mention FACTS_JSON or that you are an AI. "
    'Reply as JSON only: {"answer": "..."}.'
)


def _allowed(facts) -> list[float]:
    """Every number anywhere in the facts, flattened — the only numbers the
    narrative may use."""
    out: list[float] = []

    def walk(value) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            out.append(float(value))
        elif isinstance(value, str):
            out.extend(_nums(value))
        elif isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                walk(v)

    walk(facts)
    return out


def _bound(text: str, allowed: list[float]) -> bool:
    for number in _nums(text):
        if not any(abs(number - c) <= max(0.05, 0.005 * max(1.0, abs(number))) for c in allowed):
            return False
    return True


def narrate(*, question: str, facts: dict, memory_turns: list[dict] | None = None,
            client=None, max_tokens: int = 400) -> str | None:
    """A business-language answer, or ``None`` to keep the template.

    ``None`` is returned when there is no live model, when the model errors or
    returns nothing, or when the answer cites a number not in ``facts``.
    """
    client = client or EYQClient()
    if getattr(client, "mock", False):
        return None                         # no live model: keep the template

    parts = []
    if memory_turns:
        parts.append("RECENT_CONVERSATION:\n" + as_prompt(memory_turns))
    parts.append(f"QUESTION: {question}")
    parts.append("FACTS_JSON: " + json.dumps(facts, default=str)[:6000])
    messages = [{"role": "system", "content": _SYSTEM},
                {"role": "user", "content": "\n\n".join(parts)}]
    try:
        raw = client.complete(messages, max_tokens=max_tokens)
        answer = str(extract_json_object(raw).get("answer") or "").strip()
    except Exception:  # noqa: BLE001 - never break a turn on the narrative
        return None
    if not answer or not _bound(answer, _allowed(facts)):
        return None
    return answer
