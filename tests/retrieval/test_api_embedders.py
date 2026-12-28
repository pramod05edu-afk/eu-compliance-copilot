import json

import httpx
import numpy as np
import pytest

from compliance_copilot.retrieval.chunking import Chunk
from compliance_copilot.retrieval.dense import DenseRetriever
from compliance_copilot.retrieval.embeddings import (
    EmbeddingError,
    GeminiEmbedder,
    HashingEmbedder,
    JinaEmbedder,
)
from compliance_copilot.retrieval.pipeline import make_embedder


def fake_api(calls: list[dict], statuses: list[int] | None = None) -> httpx.Client:
    """A Gemini batchEmbedContents stand-in: vector = [len(text), 1, 0, ...]."""
    statuses = list(statuses or [])

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append({"url": str(request.url), "key": request.headers["x-goog-api-key"], **body})
        if statuses:
            status = statuses.pop(0)
            if status != 200:
                return httpx.Response(status, headers={"retry-after": "3"}, text="busy")
        vectors = [
            {"values": [float(len(r["content"]["parts"][0]["text"])), 1.0, 0.0, 0.0]}
            for r in body["requests"]
        ]
        return httpx.Response(200, json={"embeddings": vectors})

    return httpx.Client(transport=httpx.MockTransport(handler))


def embedder(
    calls: list[dict], statuses: list[int] | None = None, batch_size: int = 100
) -> GeminiEmbedder:
    waits: list[float] = []
    e = GeminiEmbedder(
        api_key="k",
        dim=4,
        client=fake_api(calls, statuses),
        sleep=waits.append,
        batch_size=batch_size,
    )
    e.waits = waits  # type: ignore[attr-defined]
    return e


def test_documents_are_batched_normalised_and_use_the_document_task() -> None:
    calls: list[dict] = []
    matrix = embedder(calls, batch_size=2).embed(["a", "bb", "ccc"])

    assert matrix.shape == (3, 4)
    assert np.allclose(np.linalg.norm(matrix, axis=1), 1.0)
    assert [len(c["requests"]) for c in calls] == [2, 1]
    first = calls[0]["requests"][0]
    assert first["taskType"] == "RETRIEVAL_DOCUMENT"
    assert first["outputDimensionality"] == 4
    assert first["model"] == "models/gemini-embedding-001"
    assert calls[0]["url"].endswith("/models/gemini-embedding-001:batchEmbedContents")
    assert calls[0]["key"] == "k"


def test_query_uses_the_query_task_and_prefetch_avoids_extra_calls() -> None:
    calls: list[dict] = []
    e = embedder(calls)
    e.prefetch_queries(["q1", "q2", "q1"])
    assert len(calls) == 1 and len(calls[0]["requests"]) == 2
    assert calls[0]["requests"][0]["taskType"] == "RETRIEVAL_QUERY"

    assert np.isclose(np.linalg.norm(e.embed_query("q1")), 1.0)
    assert len(calls) == 1  # served from the cache
    e.embed_query("new question")
    assert len(calls) == 2


def test_rate_limit_is_retried_with_retry_after() -> None:
    calls: list[dict] = []
    e = embedder(calls, statuses=[429, 200])
    assert e.embed(["a"]).shape == (1, 4)
    assert e.waits == [3.0]  # type: ignore[attr-defined]


def test_query_gives_up_after_one_retry() -> None:
    calls: list[dict] = []
    e = embedder(calls, statuses=[503, 503, 200])
    with pytest.raises(EmbeddingError, match="after 2 attempts"):
        e.embed_query("q")


def test_client_errors_are_not_retried() -> None:
    calls: list[dict] = []
    with pytest.raises(EmbeddingError, match="HTTP 400"):
        embedder(calls, statuses=[400]).embed(["a"])
    assert len(calls) == 1


def test_network_errors_are_retried() -> None:
    attempts = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.ConnectError("down")

    e = GeminiEmbedder(
        api_key="k",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda _: None,
    )
    with pytest.raises(EmbeddingError, match="network error"):
        e.embed_query("q")
    assert len(attempts) == 2


def test_missing_key_is_a_clear_error() -> None:
    with pytest.raises(EmbeddingError, match="EMBEDDING_API_KEY"):
        GeminiEmbedder(api_key=None).embed(["a"])


def test_dense_search_falls_back_to_nothing_when_the_api_fails() -> None:
    chunks = [Chunk(id="x:art:1#0", provision_id="x:art:1", lang="en", heading="h", text="t")]

    class Down(HashingEmbedder):
        def embed_query(self, text: str) -> np.ndarray:
            raise EmbeddingError("down")

    assert DenseRetriever(chunks, Down()).search("anything") == []


def test_make_embedder_picks_gemini_with_the_configured_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from compliance_copilot.config import get_settings

    monkeypatch.setenv("EMBEDDING_API_KEY", "secret")
    get_settings.cache_clear()
    try:
        made = make_embedder("gemini-embedding-001")
        assert isinstance(made, GeminiEmbedder)
        assert made.name == "gemini-embedding-001-768"
        assert made._api_key == "secret"
    finally:
        get_settings.cache_clear()
    assert isinstance(make_embedder("hashing"), HashingEmbedder)


def jina(calls: list[dict], waits: list[float], now: list[float]) -> JinaEmbedder:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append({"auth": request.headers["authorization"], **body})
        # Return rows out of order: the client must sort them by "index".
        data = [
            {"index": i, "embedding": [float(len(t)), 1.0, 0.0, 0.0]}
            for i, t in enumerate(body["input"])
        ]
        return httpx.Response(200, json={"data": list(reversed(data))})

    return JinaEmbedder(
        api_key="m",
        dim=4,
        batch_size=2,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda s: (waits.append(s), now.__setitem__(0, now[0] + s)),  # type: ignore[func-returns-value]
        clock=lambda: now[0],
    )


def test_jina_batches_keeps_order_and_spaces_out_calls() -> None:
    calls: list[dict] = []
    waits: list[float] = []
    now = [100.0]
    matrix = jina(calls, waits, now).embed(["a", "bbb", "cc"])

    assert [c["input"] for c in calls] == [["a", "bbb"], ["cc"]]
    assert calls[0]["model"] == "jina-embeddings-v3" and calls[0]["auth"] == "Bearer m"
    assert calls[0]["task"] == "retrieval.passage" and calls[0]["dimensions"] == 4
    assert matrix.shape == (3, 4)
    # Row order follows the inputs, even though the API answered in reverse.
    assert matrix[0][0] < matrix[1][0] and matrix[2][0] < matrix[1][0]
    assert waits == [pytest.approx(4.0)]  # second call waited to stay under the token limit


def test_make_embedder_defaults_to_jina(monkeypatch: pytest.MonkeyPatch) -> None:
    from compliance_copilot.config import get_settings
    from compliance_copilot.retrieval.embeddings import DEFAULT_MODEL

    monkeypatch.setenv("EMBEDDING_API_KEY", "k")
    get_settings.cache_clear()
    try:
        made = make_embedder(DEFAULT_MODEL)
        assert isinstance(made, JinaEmbedder)
        assert made.name == "jina-embeddings-v3-1024"
    finally:
        get_settings.cache_clear()
