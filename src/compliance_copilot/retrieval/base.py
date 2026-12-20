"""Shared types for all retrievers."""

from dataclasses import dataclass
from typing import Protocol

from compliance_copilot.retrieval.chunking import Chunk


@dataclass(frozen=True)
class Hit:
    """One search result."""

    chunk: Chunk
    score: float


class Retriever(Protocol):
    """Anything that can rank chunks for a query."""

    name: str

    def search(self, query: str, k: int = 10) -> list[Hit]: ...


def top_provisions(hits: list[Hit], k: int) -> list[str]:
    """Collapse chunk hits to distinct provision ids, keeping the best rank of each."""
    seen: list[str] = []
    for hit in hits:
        if hit.chunk.provision_id not in seen:
            seen.append(hit.chunk.provision_id)
        if len(seen) == k:
            break
    return seen
