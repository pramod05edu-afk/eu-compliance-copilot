"""FastAPI application entry point."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from importlib.resources import files
from typing import Annotated, Protocol

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator

from compliance_copilot import __version__
from compliance_copilot.agent.graph import CopilotAgent
from compliance_copilot.answer.models import Answer
from compliance_copilot.answer.service import AnswerService
from compliance_copilot.api.ratelimit import RateLimiter, client_key
from compliance_copilot.config import get_settings
from compliance_copilot.llm.client import LLMError, OpenAICompatibleClient
from compliance_copilot.retrieval.base import Retriever
from compliance_copilot.retrieval.pipeline import build_retrievers, make_embedder

logger = logging.getLogger("compliance_copilot")


@lru_cache
def get_retrievers() -> dict[str, Retriever]:
    """Load the corpus, the embedding model and the indexes once per process (the slow part)."""
    settings = get_settings()
    embedder = make_embedder(settings.embedding_model)
    return {
        lang: build_retrievers(settings.data_dir, lang, embedder)["hybrid"] for lang in ("en", "de")
    }


class Answerer(Protocol):
    """The one-pass pipeline and the agent both look like this."""

    def answer(self, question: str, lang: str | None = None) -> Answer: ...


@lru_cache
def get_service() -> Answerer:
    """Retrievers plus the LLM client, wrapped in the agent unless ANSWER_MODE=pipeline.
    Needs LLM_API_KEY."""
    settings = get_settings()
    if settings.llm_api_key is None:
        raise HTTPException(503, "LLM is not configured (set LLM_API_KEY)")
    retrievers = get_retrievers()
    llm = OpenAICompatibleClient(
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        reasoning_effort=settings.llm_reasoning_effort or None,
        timeout=settings.llm_timeout_seconds,
    )
    service = AnswerService(retrievers, llm)
    return service if settings.answer_mode == "pipeline" else CopilotAgent(service)


@lru_cache
def get_rate_limiter() -> RateLimiter:
    settings = get_settings()
    return RateLimiter(settings.rate_limit_per_minute, settings.daily_request_cap)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(
        level=get_settings().log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if get_settings().warmup:  # pragma: no cover - exercised in the container, not in tests
        get_retrievers()  # no LLM key needed, so a misconfigured key can't crash startup
    yield


app = FastAPI(title="EU Compliance Copilot", version=__version__, lifespan=lifespan)


class HealthResponse(BaseModel):
    """Body returned by the health endpoint."""

    status: str
    version: str
    git_sha: str
    environment: str


class AskRequest(BaseModel):
    question: str = Field(min_length=3)
    lang: str | None = Field(default=None, pattern="^(en|de)$")

    @field_validator("question")
    @classmethod
    def within_length_cap(cls, value: str) -> str:
        value = value.strip()
        limit = get_settings().max_question_chars
        if len(value) > limit:
            raise ValueError(f"question must be at most {limit} characters")
        return value


def _health(status: str) -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status=status, version=__version__, git_sha=settings.git_sha, environment=settings.app_env
    )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe used by the hosting platform and by CI smoke tests."""
    return _health("ok")


@app.get("/ready", response_model=HealthResponse)
def ready() -> HealthResponse:
    """Readiness probe: 200 once the indexes are loaded (the first call loads them)."""
    get_retrievers()
    return _health("ready")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index() -> str:
    """One static page that calls POST /ask."""
    return files("compliance_copilot.api").joinpath("static/index.html").read_text("utf-8")


@app.post("/ask", response_model=Answer)
def ask(
    body: AskRequest,
    request: Request,
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    service: Annotated[Answerer, Depends(get_service)],
) -> Answer:
    """Answer a question about the AI Act or the CRA, with checked citations."""
    peer = request.client.host if request.client else None
    decision = limiter.check(client_key(request.headers.get("x-forwarded-for"), peer))
    if not decision.allowed:
        raise HTTPException(
            429, decision.reason, headers={"Retry-After": str(decision.retry_after_seconds)}
        )
    try:
        return service.answer(body.question, body.lang)
    except LLMError as exc:
        logger.warning("LLM call failed: %s", exc)
        if exc.status == 429:  # the provider's free quota is exhausted for now
            wait = str(int(exc.retry_after or 30))
            raise HTTPException(
                503,
                "The language model is busy, please retry shortly",
                headers={"Retry-After": wait},
            ) from exc
        raise HTTPException(502, "The language model is unavailable, please retry later") from exc
