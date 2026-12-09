"""Phase 4 — LLM business narrative, bound to the gathered facts. A number the
facts don't contain is rejected; with no live model the template is kept; recent
memory and the question reach the prompt."""

from __future__ import annotations

from agent.llm import EYQClient
from backend.app.supervisor.narrate import narrate

FACTS = {"concept": "Formula", "records": 119965, "rows": [{"dim": "Active", "value": 80}]}


class StubLLM:
    mock = False

    def __init__(self, reply: str):
        self.reply = reply
        self.seen: list[dict] = []

    def complete(self, messages, max_tokens: int = 400) -> str:
        self.seen = messages
        return self.reply


def test_narrate_uses_an_answer_whose_numbers_are_in_the_facts():
    stub = StubLLM('{"answer": "There are 119,965 formulas, with 80 active."}')
    out = narrate(question="How many formulas?", facts=FACTS, client=stub)
    assert out == "There are 119,965 formulas, with 80 active."


def test_narrate_rejects_an_answer_with_an_invented_number():
    stub = StubLLM('{"answer": "There are 999 formulas."}')
    assert narrate(question="How many formulas?", facts=FACTS, client=stub) is None


def test_narrate_is_a_noop_without_a_live_model():
    # a mock client (no endpoint/key) keeps the deterministic template
    assert narrate(question="How many formulas?", facts=FACTS,
                   client=EYQClient(mock=True)) is None


def test_narrate_passes_memory_and_question_to_the_model():
    stub = StubLLM('{"answer": "Formula has 119,965 records."}')
    narrate(question="and how many?", facts=FACTS,
            memory_turns=[{"role": "user", "content": "tell me about Formula"}], client=stub)
    prompt = stub.seen[-1]["content"]
    assert "tell me about Formula" in prompt and "and how many?" in prompt


def test_narrate_rejects_empty_or_bad_json():
    assert narrate(question="q", facts=FACTS, client=StubLLM("not json at all")) is None
    assert narrate(question="q", facts=FACTS, client=StubLLM('{"answer": ""}')) is None
