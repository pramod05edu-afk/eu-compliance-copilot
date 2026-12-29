from typing import Any

import pytest

from compliance_copilot.agent.graph import CopilotAgent
from compliance_copilot.agent.rewrite import REWRITE_PROMPT, rewrite_query
from compliance_copilot.agent.routing import detect_regulation, filter_regulation
from compliance_copilot.answer.service import AnswerService
from compliance_copilot.llm.client import LLMError
from compliance_copilot.retrieval.base import Hit
from compliance_copilot.retrieval.chunking import Chunk

from ..answer.conftest import chunk

ANSWER_ART50 = {"answerable": True, "answer": "Tell users.", "citations": ["ai_act:art:50"]}
NOT_ANSWERABLE = {"answerable": False, "answer": "Not covered.", "citations": []}


class ScriptedLLM:
    """Returns the next reply for each call; records which prompts it got."""

    model = "fake-llm"

    def __init__(self, *replies: dict[str, Any] | Exception) -> None:
        self.replies = list(replies)
        self.systems: list[str] = []

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.systems.append(system)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class KeywordRetriever:
    """Finds Article 50 only when the query uses the law's own words."""

    name = "keyword"

    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, query: str, k: int = 10) -> list[Hit]:
        self.queries.append(query)
        if "interact directly" in query:
            ranked = [chunk("ai_act:art:50", "Providers shall ensure that AI systems ...")]
        else:
            ranked = [chunk("ai_act:art:3", "Definitions"), chunk("cra:art:13", "Manufacturers")]
        return [Hit(c, 1.0 / (i + 1)) for i, c in enumerate(ranked[:k])]


def agent(llm: ScriptedLLM) -> tuple[CopilotAgent, KeywordRetriever]:
    retriever = KeywordRetriever()
    service = AnswerService({"en": retriever, "de": retriever}, llm)
    return CopilotAgent(service, clock=lambda: 0.0), retriever


def test_first_try_success_needs_one_llm_call() -> None:
    llm = ScriptedLLM({"answerable": True, "answer": "Definitions.", "citations": ["ai_act:art:3"]})
    bot, retriever = agent(llm)
    result = bot.answer("What is an AI system?")
    assert not result.refused
    assert result.steps == ["route", "retrieve", "answer", "verify:ok"]
    assert result.rewritten_query is None
    assert len(llm.systems) == 1 and retriever.queries == ["What is an AI system?"]


def test_rewrites_colloquial_question_and_retries() -> None:
    rewrite = {"in_scope": True, "query": "AI system intended to interact directly with persons"}
    llm = ScriptedLLM(NOT_ANSWERABLE, rewrite, ANSWER_ART50)
    bot, retriever = agent(llm)
    result = bot.answer("Do I have to tell users they talk to a chatbot?")

    assert not result.refused
    assert [c.id for c in result.citations] == ["ai_act:art:50"]
    assert result.rewritten_query == rewrite["query"]
    assert result.steps == [
        "route", "retrieve", "answer", "verify:not_answerable",
        "rewrite", "retrieve", "answer", "verify:ok",
    ]  # fmt: skip
    assert retriever.queries[1] == rewrite["query"]
    assert llm.systems[1] == REWRITE_PROMPT
    # new results first, the first attempt's results kept behind them
    assert result.retrieved == ["ai_act:art:50", "ai_act:art:3", "cra:art:13"]


def test_retries_only_once() -> None:
    rewrite = {"in_scope": True, "query": "something else"}
    llm = ScriptedLLM(NOT_ANSWERABLE, rewrite, NOT_ANSWERABLE)
    result = agent(llm)[0].answer("Are cookies allowed?")
    assert result.refused and result.refusal_reason == "not_answerable"
    assert result.steps[-1] == "verify:not_answerable"
    assert len(llm.systems) == 3  # answer, rewrite, answer: never more


def test_out_of_scope_stops_after_rewrite() -> None:
    llm = ScriptedLLM(NOT_ANSWERABLE, {"in_scope": False, "query": ""})
    result = agent(llm)[0].answer("How much is a GDPR fine?")
    assert result.refused
    assert result.steps[-1] == "rewrite:out_of_scope"
    assert len(llm.systems) == 2


def test_failed_rewrite_keeps_first_refusal() -> None:
    llm = ScriptedLLM(NOT_ANSWERABLE, LLMError("rate limited", status=429))
    result = agent(llm)[0].answer("chatbot?")
    assert result.refused and result.answer == "Not covered."
    assert result.steps[-1] == "rewrite:failed"


def test_invalid_citation_also_triggers_retry() -> None:
    made_up = {"answerable": True, "answer": "x", "citations": ["gdpr:art:83"]}
    rewrite = {"in_scope": True, "query": "interact directly"}
    llm = ScriptedLLM(made_up, rewrite, ANSWER_ART50)
    result = agent(llm)[0].answer("q")
    assert "verify:no_valid_citation" in result.steps and not result.refused


def test_rewrite_schema_errors_raise() -> None:
    with pytest.raises(LLMError):
        rewrite_query(ScriptedLLM({"query": 1}), "q")
    long = rewrite_query(ScriptedLLM({"in_scope": True, "query": " x" * 400}), "q")
    assert len(long.query) == 400


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What does the CRA say about updates?", "cra"),
        ("Pflichten nach der Cyberresilienzverordnung", "cra"),
        ("Is a smart toy a product with digital elements?", "cra"),
        ("Which practices does the AI Act ban?", "ai_act"),
        ("Was regelt die KI-Verordnung?", "ai_act"),
        ("How do the AI Act and the CRA interact?", None),
        ("What is a high-risk system?", None),
    ],
)
def test_detect_regulation(question: str, expected: str | None) -> None:
    assert detect_regulation(question) == expected


def test_routing_filters_to_one_regulation() -> None:
    chunks: list[Chunk] = [chunk("ai_act:art:3"), chunk("cra:art:13")]
    assert [c.provision_id for c in filter_regulation(chunks, "cra")] == ["cra:art:13"]
    assert filter_regulation(chunks, None) == chunks
    only_ai = [chunk("ai_act:art:3")]
    assert filter_regulation(only_ai, "cra") == only_ai  # nothing matched: keep everything


def test_routed_question_searches_only_that_law() -> None:
    llm = ScriptedLLM({"answerable": True, "answer": "x", "citations": ["cra:art:13"]})
    result = agent(llm)[0].answer("What must manufacturers do under the CRA?")
    assert result.retrieved == ["cra:art:13"]


def test_mermaid_diagram_lists_every_node() -> None:
    diagram = agent(ScriptedLLM())[0].mermaid()
    for node in ("route", "retrieve", "answer", "verify", "rewrite"):
        assert node in diagram
