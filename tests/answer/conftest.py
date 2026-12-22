from typing import Any

import pytest

from compliance_copilot.retrieval.base import Hit
from compliance_copilot.retrieval.chunking import Chunk


def chunk(provision_id: str, text: str = "text", index: int = 0) -> Chunk:
    regulation, kind, number = provision_id.split(":")
    names = {"art": "Article", "rct": "Recital", "anx": "Annex"}
    heading = (
        f"{'AI Act' if regulation == 'ai_act' else 'Cyber Resilience Act'} {names[kind]} {number}"
    )
    return Chunk(
        id=f"{provision_id}#{index}",
        provision_id=provision_id,
        lang="en",
        heading=heading,
        text=text,
    )


class StaticRetriever:
    """Returns the same ranked chunks for every query."""

    name = "static"

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = chunks
        self.queries: list[str] = []

    def search(self, query: str, k: int = 10) -> list[Hit]:
        self.queries.append(query)
        return [Hit(c, 1.0 / (i + 1)) for i, c in enumerate(self.chunks[:k])]


class FakeLLM:
    """Records the prompt and returns a canned JSON answer."""

    model = "fake-llm"

    def __init__(self, reply: dict[str, Any]) -> None:
        self.reply = reply
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def complete_json(self, system: str, user: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((system, user, schema))
        return self.reply


@pytest.fixture
def ranked() -> list[Chunk]:
    return [
        chunk("ai_act:art:5", "The following AI practices shall be prohibited."),
        chunk("ai_act:rct:28", "Some practices are particularly harmful."),
        chunk("ai_act:art:5", "(b) exploiting vulnerabilities", index=1),
        chunk("ai_act:art:99", "Fines up to EUR 35 000 000."),
    ]
