"""Data shapes for the answer layer."""

from typing import Any

from pydantic import BaseModel, Field


class LLMAnswer(BaseModel):
    """What the LLM must return. Validated before we trust any of it."""

    answerable: bool
    answer: str
    citations: list[str] = Field(default_factory=list)


def llm_answer_schema(allowed_citations: list[str]) -> dict[str, Any]:
    """Strict JSON schema. Citations are an enum of the provision ids we actually sent,
    so a provider with constrained decoding *cannot* cite anything else."""
    citation: dict[str, Any] = {"type": "string"}
    if allowed_citations:
        citation["enum"] = allowed_citations
    return {
        "type": "object",
        "properties": {
            "answerable": {"type": "boolean"},
            "answer": {"type": "string"},
            "citations": {"type": "array", "items": citation},
        },
        "required": ["answerable", "answer", "citations"],
        "additionalProperties": False,
    }


class Citation(BaseModel):
    """A provision the answer relies on, with a link to the official text."""

    id: str  # e.g. "ai_act:art:5"
    label: str  # e.g. "AI Act Article 5 – Prohibited AI practices"
    url: str


class Answer(BaseModel):
    """What the API returns."""

    question: str
    lang: str
    answer: str
    citations: list[Citation]
    refused: bool
    refusal_reason: str | None = None  # "not_answerable" | "no_valid_citation" | "no_context"
    retrieved: list[str]  # provision ids given to the LLM, best first
    dropped_citations: list[str] = Field(default_factory=list)  # cited but not retrieved
    model: str
    latency_ms: int
    steps: list[str] = Field(default_factory=list)  # agent trace, e.g. ["route", "retrieve", ...]
    rewritten_query: str | None = None  # set when the agent retried with legal vocabulary
