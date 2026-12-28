"""Embedding models behind one small interface, so the provider is a config choice.

- ``JinaEmbedder``: Jina AI's embedding API (free key, no card). The default since Step 4c:
  the app needs no local model and fits a 512 MB free host (ADR 0007).
- ``GeminiEmbedder``: Gemini embedding API. Works, but its free tier counts every text in a
  batch as one request (1,000 per day), too few to embed the corpus in one go.
- ``FastEmbedEmbedder``: a multilingual model that runs locally on CPU (ONNX, no
  GPU, no API key). The Step 2-4b default, still available for offline experiments.
- ``HashingEmbedder``: deterministic and dependency-free, for fast unit tests only.
"""

import hashlib
import logging
import re
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx
import numpy as np
from numpy.typing import NDArray

DEFAULT_MODEL = "jina-embeddings-v3"
LOCAL_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

logger = logging.getLogger(__name__)

Matrix = NDArray[np.float32]


class Embedder(Protocol):
    """Turns texts into L2-normalised vectors (so a dot product is cosine similarity)."""

    name: str

    def embed(self, texts: list[str]) -> Matrix:
        """Vectors for documents (the corpus chunks)."""
        ...

    def embed_query(self, text: str) -> NDArray[np.float32]:
        """Vector for one search query. Some models embed queries differently."""
        ...


class EmbeddingError(RuntimeError):
    """The embedding provider failed. Search falls back to BM25 when this happens."""


def normalize(matrix: Matrix) -> Matrix:
    """Scale every row to length 1."""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return (matrix / np.where(norms == 0, 1, norms)).astype(np.float32)


class FastEmbedEmbedder:
    """Local CPU embedding model via fastembed (downloads ~220 MB once, then cached)."""

    def __init__(self, model: str = LOCAL_MODEL, batch_size: int = 64) -> None:
        from fastembed import TextEmbedding  # imported lazily: heavy, not needed by tests

        self.name = model
        self._model = TextEmbedding(model)
        self._batch_size = batch_size

    def embed(self, texts: list[str]) -> Matrix:  # pragma: no cover - needs the model
        vectors = list(self._model.embed(texts, batch_size=self._batch_size))
        return normalize(np.asarray(vectors, dtype=np.float32))

    def embed_query(self, text: str) -> NDArray[np.float32]:  # pragma: no cover - needs the model
        return self.embed([text])[0]


class HashingEmbedder:
    """Bag of hashed words. Not semantic at all: only for testing the plumbing."""

    def __init__(self, dim: int = 256) -> None:
        self.name = f"hashing-{dim}"
        self.dim = dim

    def embed(self, texts: list[str]) -> Matrix:
        matrix = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"\w+", text.lower()):
                bucket = int(hashlib.md5(word.encode(), usedforsecurity=False).hexdigest(), 16)
                matrix[row, bucket % self.dim] += 1.0
        return normalize(matrix)

    def embed_query(self, text: str) -> NDArray[np.float32]:
        return self.embed([text])[0]


class ApiEmbedder:
    """Shared HTTP logic for embedding APIs: batching, throttling, retries, normalisation.

    Building the corpus index is a one-off batch job, so it retries patiently on 429. A query
    happens during a user request, so it retries once and otherwise lets the caller fall back
    to BM25. ``min_interval`` spaces out calls for providers with a requests-per-second limit.
    """

    RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
    provider = "embedding"

    def __init__(
        self,
        model: str,
        api_key: str | None,
        dim: int,
        batch_size: int,
        min_interval: float = 0.0,
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.model = model
        self.name = f"{model}-{dim}"  # part of the index fingerprint
        self.dim = dim
        self._api_key = api_key
        self._batch_size = batch_size
        self._min_interval = min_interval
        self._client = client or httpx.Client(timeout=timeout_seconds)
        self._sleep = sleep
        self._clock = clock
        self._last_call = float("-inf")
        self._query_cache: dict[str, NDArray[np.float32]] = {}

    # Provider-specific parts.
    def _url(self) -> str:
        raise NotImplementedError

    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _body(self, texts: list[str], task: str) -> dict[str, Any]:
        raise NotImplementedError

    def _vectors(self, payload: dict[str, Any]) -> list[list[float]]:
        raise NotImplementedError

    # Public interface.
    def embed(self, texts: list[str]) -> Matrix:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self._batch_size):
            batch = texts[start : start + self._batch_size]
            vectors.extend(self._request(batch, "document", retries=8))
            if len(texts) > self._batch_size:
                logger.info("embedded %d/%d chunks", start + len(batch), len(texts))
        return normalize(np.asarray(vectors, dtype=np.float32).reshape(len(texts), self.dim))

    def embed_query(self, text: str) -> NDArray[np.float32]:
        if text in self._query_cache:
            return self._query_cache[text]
        vector = self._request([text], "query", retries=1)
        return normalize(np.asarray(vector, dtype=np.float32))[0]

    def prefetch_queries(self, queries: list[str]) -> None:
        """Embed many queries up front with batch calls and patient retries (evaluation)."""
        missing = [q for q in dict.fromkeys(queries) if q not in self._query_cache]
        for start in range(0, len(missing), self._batch_size):
            batch = missing[start : start + self._batch_size]
            rows = normalize(np.asarray(self._request(batch, "query", retries=8), dtype=np.float32))
            for query, row in zip(batch, rows, strict=True):
                self._query_cache[query] = row

    def _throttle(self) -> None:
        wait = self._last_call + self._min_interval - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._last_call = self._clock()

    def _request(self, texts: list[str], task: str, retries: int) -> list[list[float]]:
        if not self._api_key:
            raise EmbeddingError(f"set EMBEDDING_API_KEY (a free {self.provider} API key)")
        body = self._body(texts, task)
        problem = ""
        for attempt in range(retries + 1):
            wait = min(2.0**attempt, 60.0)
            self._throttle()
            try:
                response = self._client.post(self._url(), json=body, headers=self._headers())
            except httpx.HTTPError as err:
                problem = f"network error: {err}"
            else:
                if response.status_code == 200:
                    return self._vectors(response.json())
                problem = f"HTTP {response.status_code}: {response.text[:200]}"
                if response.status_code not in self.RETRYABLE_STATUS:
                    raise EmbeddingError(f"{self.provider} embedding API {problem}")
                retry_after = response.headers.get("retry-after", "")
                if retry_after.isdigit():
                    wait = min(float(retry_after), 60.0)
            if attempt < retries:
                logger.warning("embedding request failed (%s); retrying in %.0fs", problem, wait)
                self._sleep(wait)
        raise EmbeddingError(
            f"{self.provider} embedding API failed after {retries + 1} attempts: {problem}"
        )


class JinaEmbedder(ApiEmbedder):
    """Jina AI embeddings (``jina-embeddings-v3``: multilingual incl. German, 1024 dimensions).

    Asymmetric like Gemini: chunks use task ``retrieval.passage``, questions ``retrieval.query``.
    A free key has 10M tokens (one-off) at 100 requests and 100k tokens per minute; a batch is
    one request. The corpus (~700k tokens) takes about 8 minutes at the throttle below.
    """

    provider = "Jina"
    BASE_URL = "https://api.jina.ai/v1"
    TASKS = {"document": "retrieval.passage", "query": "retrieval.query"}

    def __init__(
        self, model: str = "jina-embeddings-v3", api_key: str | None = None, **kwargs: Any
    ):
        kwargs.setdefault("dim", 1024)
        kwargs.setdefault("batch_size", 32)  # ~32 x 200 tokens per call
        kwargs.setdefault("min_interval", 4.0)  # stays under 100k tokens per minute
        super().__init__(model, api_key, **kwargs)

    def _url(self) -> str:
        return f"{self.BASE_URL}/embeddings"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    def _body(self, texts: list[str], task: str) -> dict[str, Any]:
        return {
            "model": self.model,
            "input": texts,
            "task": self.TASKS[task],
            "dimensions": self.dim,
            "normalized": True,
        }

    def _vectors(self, payload: dict[str, Any]) -> list[list[float]]:
        rows = sorted(payload["data"], key=lambda item: item["index"])
        return [row["embedding"] for row in rows]


class GeminiEmbedder(ApiEmbedder):
    """Gemini embedding API (``batchEmbedContents``) with document/query task types.

    Vectors are cut to ``dim`` dimensions and re-normalised, as the API docs require below 3072.
    """

    provider = "Gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    TASKS = {"document": "RETRIEVAL_DOCUMENT", "query": "RETRIEVAL_QUERY"}

    def __init__(
        self, model: str = "gemini-embedding-001", api_key: str | None = None, **kwargs: Any
    ):
        kwargs.setdefault("dim", 768)
        kwargs.setdefault("batch_size", 100)
        super().__init__(model, api_key, **kwargs)

    def _url(self) -> str:
        return f"{self.BASE_URL}/models/{self.model}:batchEmbedContents"

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self._api_key or ""}

    def _body(self, texts: list[str], task: str) -> dict[str, Any]:
        return {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": self.TASKS[task],
                    "outputDimensionality": self.dim,
                }
                for text in texts
            ]
        }

    def _vectors(self, payload: dict[str, Any]) -> list[list[float]]:
        return [item["values"] for item in payload["embeddings"]]
