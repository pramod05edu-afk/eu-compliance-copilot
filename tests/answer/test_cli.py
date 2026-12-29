import json

import pytest
from fastapi import HTTPException

from compliance_copilot.answer import cli
from compliance_copilot.answer.models import Answer
from compliance_copilot.answer.service import AnswerService

from .conftest import FakeLLM, StaticRetriever, chunk


@pytest.fixture
def fake_service(monkeypatch: pytest.MonkeyPatch) -> None:
    retriever = StaticRetriever([chunk("ai_act:art:5", "prohibited")])
    reply = {"answerable": True, "answer": "See Article 5.", "citations": ["ai_act:art:5"]}
    service = AnswerService({"en": retriever, "de": retriever}, FakeLLM(reply))
    monkeypatch.setattr(cli, "get_service", lambda: service)


def test_prints_answer_and_citations(
    fake_service: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["Which practices are prohibited?"]) == 0
    out = capsys.readouterr().out
    assert "See Article 5." in out and "AI Act Article 5" in out and "[answered" in out


def test_json_output(fake_service: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["q?", "--json", "--lang", "de"]) == 0
    assert json.loads(capsys.readouterr().out)["lang"] == "de"


def test_missing_key_exits_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom() -> AnswerService:
        raise HTTPException(503, "LLM is not configured (set LLM_API_KEY)")

    monkeypatch.setattr(cli, "get_service", boom)
    assert cli.main(["q?"]) == 2
    assert "LLM_API_KEY" in capsys.readouterr().out


def test_prints_agent_steps_and_rewritten_query(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    retriever = StaticRetriever([chunk("ai_act:art:50", "interact directly")])
    reply = {"answerable": True, "answer": "Tell users.", "citations": ["ai_act:art:50"]}
    service = AnswerService({"en": retriever, "de": retriever}, FakeLLM(reply))

    class Agent:
        def answer(self, question: str, lang: str | None = None) -> Answer:
            result = service.answer(question, lang)
            return result.model_copy(
                update={"steps": ["route", "rewrite"], "rewritten_query": "interact directly"}
            )

    monkeypatch.setattr(cli, "get_service", Agent)
    assert cli.main(["chatbot?"]) == 0
    out = capsys.readouterr().out
    assert "searched again as: interact directly" in out and "route > rewrite" in out
