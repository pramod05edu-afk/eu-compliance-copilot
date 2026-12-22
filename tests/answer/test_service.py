from typing import Any

import pytest

from compliance_copilot.answer.lang import detect_lang
from compliance_copilot.answer.models import llm_answer_schema
from compliance_copilot.answer.prompt import SYSTEM_PROMPT
from compliance_copilot.answer.service import (
    REFUSALS,
    AnswerService,
    eurlex_url,
    select_context,
)
from compliance_copilot.llm.client import LLMError
from compliance_copilot.retrieval.chunking import Chunk

from .conftest import FakeLLM, StaticRetriever, chunk


def service(chunks: list[Chunk], reply: dict[str, Any]) -> tuple[AnswerService, FakeLLM]:
    llm = FakeLLM(reply)
    retriever = StaticRetriever(chunks)
    ticks = iter([0.0, 0.25])
    return AnswerService({"en": retriever, "de": retriever}, llm, clock=lambda: next(ticks)), llm


def test_answer_with_valid_citations(ranked: list[Chunk]) -> None:
    svc, llm = service(
        ranked, {"answerable": True, "answer": "Art 5 bans...", "citations": ["ai_act:art:5"]}
    )
    result = svc.answer("Which AI practices are prohibited?")

    assert not result.refused
    assert result.lang == "en"
    assert [c.id for c in result.citations] == ["ai_act:art:5"]
    assert result.citations[0].url.endswith("CELEX:32024R1689#art_5")
    assert result.retrieved == ["ai_act:art:5", "ai_act:rct:28", "ai_act:art:99"]
    assert result.latency_ms == 250
    assert result.model == "fake-llm"
    system, user, schema = llm.calls[0]
    assert system == SYSTEM_PROMPT
    assert '<provision id="ai_act:art:5">' in user and "<language>en</language>" in user
    assert schema["properties"]["citations"]["items"]["enum"] == result.retrieved


def test_citations_not_in_context_are_dropped(ranked: list[Chunk]) -> None:
    reply = {"answerable": True, "answer": "x", "citations": ["ai_act:art:5", "ai_act:art:42"]}
    result = service(ranked, reply)[0].answer("q")
    assert [c.id for c in result.citations] == ["ai_act:art:5"]
    assert result.dropped_citations == ["ai_act:art:42"]


def test_refuses_when_no_citation_survives(ranked: list[Chunk]) -> None:
    reply = {"answerable": True, "answer": "made up", "citations": ["gdpr:art:83"]}
    result = service(ranked, reply)[0].answer("q", lang="de")
    assert result.refused and result.refusal_reason == "no_valid_citation"
    assert result.answer == REFUSALS["de"]
    assert result.citations == []


def test_refuses_when_model_says_not_answerable(ranked: list[Chunk]) -> None:
    reply = {"answerable": False, "answer": "Not covered.", "citations": []}
    result = service(ranked, reply)[0].answer("What is the GDPR fine?")
    assert result.refused and result.refusal_reason == "not_answerable"
    assert result.answer == "Not covered."


def test_refuses_without_calling_llm_when_nothing_retrieved() -> None:
    svc, llm = service([], {})
    result = svc.answer("anything")
    assert result.refused and result.refusal_reason == "no_context"
    assert llm.calls == []


def test_invalid_llm_output_raises(ranked: list[Chunk]) -> None:
    with pytest.raises(LLMError):
        service(ranked, {"answer": "missing fields", "citations": "nope"})[0].answer("q")


def test_unknown_language_falls_back_to_english(ranked: list[Chunk]) -> None:
    svc, _ = service(ranked, {"answerable": False, "answer": "", "citations": []})
    result = svc.answer("q", lang="fr")
    assert result.lang == "en"
    assert result.answer == REFUSALS["en"]


def test_select_context_respects_limits() -> None:
    chunks = [chunk(f"ai_act:art:{i}", "x" * 100) for i in range(10)]
    chunks.insert(1, chunk("ai_act:art:0", "second", index=1))
    chunks.insert(2, chunk("ai_act:art:0", "third", index=2))
    selected = select_context(chunks, max_provisions=3, max_chunks=2, max_chars=10_000)
    assert list(selected) == ["ai_act:art:0", "ai_act:art:1", "ai_act:art:2"]
    assert [c.text for c in selected["ai_act:art:0"]] == ["x" * 100, "second"]


def test_select_context_char_budget_keeps_at_least_one() -> None:
    chunks = [chunk("ai_act:art:1", "x" * 500), chunk("ai_act:art:2", "y" * 500)]
    assert list(select_context(chunks, max_chars=100)) == ["ai_act:art:1"]


def test_eurlex_url_for_cra_annex_in_german() -> None:
    assert eurlex_url("cra:anx:I", "de") == (
        "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32024R2847#anx_I"
    )


def test_schema_without_context_has_no_enum() -> None:
    assert "enum" not in llm_answer_schema([])["properties"]["citations"]["items"]


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Which AI practices are prohibited?", "en"),
        ("Welche KI-Praktiken sind verboten?", "de"),
        ("Wie lange muss ein Hersteller Updates liefern?", "de"),
        ("Gilt die Verordnung für Medizinprodukte?", "de"),
        ("", "en"),
    ],
)
def test_detect_lang(text: str, lang: str) -> None:
    assert detect_lang(text) == lang
