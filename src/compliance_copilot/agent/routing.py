"""Routing: cheap, rule-based decisions made before any LLM call."""

import re

from compliance_copilot.retrieval.chunking import Chunk

# Words that name one regulation. If a question names exactly one, we search only that one.
_REGULATION_HINTS = {
    "ai_act": [
        r"\bai act\b", r"\bki-verordnung\b", r"\bartificial intelligence act\b",
        r"\bverordnung über künstliche intelligenz\b", r"\b2024/1689\b",
    ],
    "cra": [
        r"\bcra\b", r"\bcyber ?resilience\b", r"\bcyberresilienz", r"\b2024/2847\b",
        r"\bproducts? with digital elements\b", r"\bprodukte? mit digitalen elementen\b",
    ],
}  # fmt: skip


def detect_regulation(question: str) -> str | None:
    """Return "ai_act" or "cra" if the question names exactly one of them, else None."""
    text = question.lower()
    named = [
        key
        for key, patterns in _REGULATION_HINTS.items()
        if any(re.search(pattern, text) for pattern in patterns)
    ]
    return named[0] if len(named) == 1 else None


def filter_regulation(chunks: list[Chunk], regulation: str | None) -> list[Chunk]:
    """Keep chunks of one regulation; fall back to all chunks if none match."""
    if regulation is None:
        return chunks
    kept = [chunk for chunk in chunks if chunk.provision_id.startswith(f"{regulation}:")]
    return kept or chunks
