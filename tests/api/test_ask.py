from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from compliance_copilot.agent.graph import CopilotAgent
from compliance_copilot.answer.service import AnswerService
from compliance_copilot.api import main
from compliance_copilot.api.main import app, get_rate_limiter, get_retrievers, get_service
from compliance_copilot.api.ratelimit import RateLimiter
from compliance_copilot.config import Settings
from compliance_copilot.ingest.models import Kind, Provision
from compliance_copilot.ingest.parse import write_jsonl
from compliance_copilot.llm.client import LLMError

from ..answer.conftest import FakeLLM, StaticRetriever, chunk

REPLY = {"answerable": True, "answer": "Article 5 lists them.", "citations": ["ai_act:art:5"]}


class FailingLLM(FakeLLM):
    def __init__(self, error: LLMError) -> None:
        super().__init__({})
        self.error = error

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        raise self.error


@pytest.fixture
def client() -> Iterator[TestClient]:
    retriever = StaticRetriever([chunk("ai_act:art:5", "prohibited practices")])
    limiter = RateLimiter(per_minute=2, daily_cap=100)
    app.dependency_overrides[get_service] = lambda: AnswerService(
        {"en": retriever, "de": retriever}, FakeLLM(REPLY)
    )
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_ask_returns_cited_answer(client: TestClient) -> None:
    response = client.post("/ask", json={"question": "Which AI practices are prohibited?"})
    assert response.status_code == 200
    body = response.json()
    assert body["citations"][0]["id"] == "ai_act:art:5"
    assert body["refused"] is False


@pytest.mark.parametrize(
    "payload",
    [{"question": "x" * 501}, {"question": "hi"}, {"question": "valid question", "lang": "fr"}, {}],
)
def test_input_validation(client: TestClient, payload: dict[str, Any]) -> None:
    assert client.post("/ask", json=payload).status_code == 422


def test_rate_limit_returns_429_with_retry_after(client: TestClient) -> None:
    for _ in range(2):
        assert client.post("/ask", json={"question": "a question"}).status_code == 200
    response = client.post("/ask", json={"question": "a question"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.parametrize(
    ("error", "status", "retry_after"),
    [
        (LLMError("down", status=500), 502, None),
        (LLMError("no response"), 502, None),
        (LLMError("quota", status=429, retry_after=7.5), 503, "7"),
        (LLMError("quota", status=429), 503, "30"),
    ],
)
def test_llm_failures_map_to_status(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    error: LLMError,
    status: int,
    retry_after: str | None,
) -> None:
    retriever = StaticRetriever([chunk("ai_act:art:5")])
    app.dependency_overrides[get_service] = lambda: AnswerService(
        {"en": retriever, "de": retriever}, FailingLLM(error)
    )
    response = client.post("/ask", json={"question": "a question"})
    assert response.status_code == status
    assert response.headers.get("retry-after") == retry_after
    assert "LLM call failed" in caplog.text


def test_missing_api_key_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    get_service.cache_clear()
    monkeypatch.setattr(main, "get_settings", lambda: Settings(llm_api_key=None))
    response = TestClient(app).post("/ask", json={"question": "a question"})
    assert response.status_code == 503
    get_service.cache_clear()


def test_service_is_built_from_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    processed.mkdir()
    for regulation in ("ai_act", "cra"):
        for lang in ("en", "de"):
            provision = Provision(
                id=f"{regulation}:art:1",
                regulation=regulation,
                lang=lang,
                kind=Kind.ARTICLE,
                number="1",
                title="Subject matter",
                text="This Regulation lays down rules.",
            )
            write_jsonl([provision], processed / f"{regulation}_{lang}.jsonl")
    settings = Settings(llm_api_key=SecretStr("k"), data_dir=tmp_path, embedding_model="hashing")
    get_service.cache_clear()
    get_retrievers.cache_clear()
    get_rate_limiter.cache_clear()
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    assert TestClient(app).get("/ready").json()["status"] == "ready"
    agent = get_service()
    assert isinstance(agent, CopilotAgent)  # the agent is the default answer mode
    assert set(agent.service.retrievers) == {"en", "de"}
    assert agent.service.llm.model == settings.llm_model
    assert get_rate_limiter().per_minute == settings.rate_limit_per_minute
    get_service.cache_clear()
    settings.answer_mode = "pipeline"
    assert isinstance(get_service(), AnswerService)
    get_service.cache_clear()
    get_retrievers.cache_clear()
    get_rate_limiter.cache_clear()


def test_index_page_is_served() -> None:
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "EU Compliance Copilot" in response.text
    assert 'fetch("/ask"' in response.text
