"""Read-only access to the corpus: search it and fetch whole provisions.

This is everything the MCP tools need, kept free of MCP so it is easy to test.
"""

from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from compliance_copilot.answer.service import SEARCH_DEPTH, eurlex_url
from compliance_copilot.config import get_settings
from compliance_copilot.ingest.models import Provision
from compliance_copilot.ingest.parse import read_jsonl
from compliance_copilot.ingest.sources import REGULATIONS
from compliance_copilot.retrieval.base import Retriever
from compliance_copilot.retrieval.chunking import REGULATION_NAMES, Chunk
from compliance_copilot.retrieval.pipeline import build_retrievers, make_embedder

SNIPPET_CHARS = 300
LANGS = ("en", "de")


class SearchResult(BaseModel):
    """One provision that matches a query, best first."""

    id: str  # e.g. "ai_act:art:5", pass it to get_article
    heading: str  # e.g. "AI Act Article 5 – Prohibited AI practices"
    snippet: str  # the best-matching passage, shortened
    url: str  # the official text on EUR-Lex


class ProvisionText(BaseModel):
    """The full text of one article, recital or annex."""

    id: str
    regulation: str
    lang: str
    kind: str  # "art" | "rct" | "anx"
    number: str
    title: str | None
    heading: str
    text: str
    url: str


class UnknownProvisionError(KeyError):
    """No provision with that id."""


class CorpusMissingError(RuntimeError):
    """The processed corpus is not on disk yet."""


def _snippet(chunk: Chunk) -> str:
    text = " ".join(chunk.text.split())
    return text if len(text) <= SNIPPET_CHARS else text[: SNIPPET_CHARS - 1].rstrip() + "…"


def _heading(provision: Provision) -> str:
    regulation = REGULATION_NAMES[provision.lang][provision.regulation]
    kind = {"art": "Article", "rct": "Recital", "anx": "Annex"}[provision.kind.value]
    if provision.lang == "de":
        kind = {"art": "Artikel", "rct": "Erwägungsgrund", "anx": "Anhang"}[provision.kind.value]
    title = f" – {provision.title}" if provision.title else ""
    return f"{regulation} {kind} {provision.number}{title}"


class Library:
    """Hybrid search plus an id -> provision lookup, for both languages."""

    def __init__(
        self,
        retrievers: Mapping[str, Retriever],
        provisions: Mapping[str, Mapping[str, Provision]],
    ) -> None:
        self.retrievers = retrievers
        self.provisions = provisions

    def search(
        self, query: str, lang: str = "en", regulation: str | None = None, k: int = 5
    ) -> list[SearchResult]:
        """Distinct provisions for a query. With ``regulation``, only that regulation."""
        results: dict[str, SearchResult] = {}
        for hit in self.retrievers[lang].search(query, k=SEARCH_DEPTH):
            chunk = hit.chunk
            if regulation and not chunk.provision_id.startswith(f"{regulation}:"):
                continue
            if chunk.provision_id not in results:
                results[chunk.provision_id] = SearchResult(
                    id=chunk.provision_id,
                    heading=chunk.heading,
                    snippet=_snippet(chunk),
                    url=eurlex_url(chunk.provision_id, lang),
                )
            if len(results) == k:
                break
        return list(results.values())

    def get(self, provision_id: str, lang: str = "en") -> ProvisionText:
        provision = self.provisions[lang].get(provision_id)
        if provision is None:
            raise UnknownProvisionError(provision_id)
        return ProvisionText(
            id=provision.id,
            regulation=provision.regulation,
            lang=provision.lang,
            kind=provision.kind.value,
            number=provision.number,
            title=provision.title,
            heading=_heading(provision),
            text=provision.text,
            url=eurlex_url(provision.id, lang),
        )


def load_provisions(data_dir: Path, lang: str) -> dict[str, Provision]:
    provisions: dict[str, Provision] = {}
    for regulation in REGULATIONS:
        for provision in read_jsonl(data_dir / "processed" / f"{regulation.key}_{lang}.jsonl"):
            provisions[provision.id] = provision
    return provisions


@lru_cache
def get_library() -> Library:
    """Load the corpus and indexes once (the slow part, a few seconds)."""
    settings = get_settings()
    if not (settings.data_dir / "processed").is_dir():
        raise CorpusMissingError(
            f"No corpus in {settings.data_dir.resolve() / 'processed'}. "
            "Run `uv run copilot-ingest all` in the project folder first."
        )
    embedder = make_embedder(settings.embedding_model)
    return Library(
        retrievers={
            lang: build_retrievers(settings.data_dir, lang, embedder)["hybrid"] for lang in LANGS
        },
        provisions={lang: load_provisions(settings.data_dir, lang) for lang in LANGS},
    )
