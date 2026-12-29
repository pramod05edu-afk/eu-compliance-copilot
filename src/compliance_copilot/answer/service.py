"""Question in, grounded answer out.

retrieve (hybrid) → pick top provisions within a size budget → prompt the LLM with a
strict schema → keep only citations we actually retrieved → refuse if nothing survives.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from compliance_copilot.answer.lang import detect_lang
from compliance_copilot.answer.models import Answer, Citation, LLMAnswer, llm_answer_schema
from compliance_copilot.answer.prompt import SYSTEM_PROMPT, build_context, build_user_prompt
from compliance_copilot.ingest.sources import get_regulation
from compliance_copilot.llm.client import LLMClient, LLMError
from compliance_copilot.retrieval.base import Retriever
from compliance_copilot.retrieval.chunking import Chunk

MAX_PROVISIONS = 6
MAX_CHUNKS_PER_PROVISION = 2
MAX_CONTEXT_CHARS = 6000  # ~1,500 tokens: keeps each call well inside free-tier token limits
SEARCH_DEPTH = 30

REFUSALS = {
    "en": "The AI Act and the Cyber Resilience Act do not seem to cover this question.",
    "de": "Die KI-Verordnung und die Cyberresilienzverordnung scheinen diese Frage nicht "
    "zu regeln.",
}

_EURLEX_LANG = {"en": "EN", "de": "DE"}
_ANCHOR_PREFIX = {"art": "art", "rct": "rct", "anx": "anx"}


def eurlex_url(provision_id: str, lang: str) -> str:
    """Deep link to the provision on EUR-Lex (opened by the user's browser, not by us)."""
    regulation_key, kind, number = provision_id.split(":")
    celex = get_regulation(regulation_key).celex
    language = _EURLEX_LANG.get(lang, "EN")
    return (
        f"https://eur-lex.europa.eu/legal-content/{language}/TXT/?uri=CELEX:{celex}"
        f"#{_ANCHOR_PREFIX[kind]}_{number}"
    )


def select_context(
    hits_chunks: list[Chunk],
    max_provisions: int = MAX_PROVISIONS,
    max_chunks: int = MAX_CHUNKS_PER_PROVISION,
    max_chars: int = MAX_CONTEXT_CHARS,
) -> dict[str, list[Chunk]]:
    """Group ranked chunks by provision (best first) and stop at the size budget."""
    selected: dict[str, list[Chunk]] = {}
    used = 0
    for chunk in hits_chunks:
        group = selected.get(chunk.provision_id)
        if group is None and len(selected) >= max_provisions:
            continue
        if group is not None and len(group) >= max_chunks:
            continue
        cost = len(chunk.text) + (len(chunk.heading) if group is None else 0)
        if used + cost > max_chars and selected:
            continue
        selected.setdefault(chunk.provision_id, []).append(chunk)
        used += cost
    return selected


@dataclass(frozen=True)
class Draft:
    """One LLM attempt, already checked: only citations we retrieved survive."""

    answer: str
    citations: list[str]
    dropped: list[str]
    refusal: str | None = None  # "not_answerable" | "no_valid_citation" | "no_context"


class AnswerService:
    """Wires retrieval and the LLM together. One instance serves both languages.

    ``answer`` is the fixed one-pass pipeline (Step 4). The agent (Step 5) calls the
    same building blocks, ``retrieve``, ``draft`` and ``finish``, in a loop.
    """

    def __init__(
        self,
        retrievers: Mapping[str, Retriever],
        llm: LLMClient,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.retrievers = retrievers
        self.llm = llm
        self._clock = clock

    def language(self, question: str, lang: str | None) -> str:
        language = lang or detect_lang(question)
        return language if language in self.retrievers else "en"

    def search(self, query: str, language: str) -> list[Chunk]:
        """Ranked chunks for a query (best first)."""
        return [hit.chunk for hit in self.retrievers[language].search(query, k=SEARCH_DEPTH)]

    def retrieve(self, query: str, language: str) -> dict[str, list[Chunk]]:
        return select_context(self.search(query, language))

    def draft(self, question: str, language: str, context_chunks: dict[str, list[Chunk]]) -> Draft:
        """Ask the LLM once and check its citations against what we sent."""
        if not context_chunks:
            return Draft(REFUSALS[language], [], [], "no_context")
        retrieved = list(context_chunks)
        user = build_user_prompt(question, language, build_context(context_chunks))
        raw = self.llm.complete_json(SYSTEM_PROMPT, user, llm_answer_schema(retrieved))
        try:
            parsed = LLMAnswer.model_validate(raw)
        except ValueError as exc:
            raise LLMError("LLM output did not match the answer schema") from exc

        valid = [c for c in dict.fromkeys(parsed.citations) if c in context_chunks]
        dropped = [c for c in parsed.citations if c not in context_chunks]
        if not parsed.answerable:
            return Draft(parsed.answer or REFUSALS[language], [], dropped, "not_answerable")
        if not valid:
            return Draft(REFUSALS[language], [], dropped, "no_valid_citation")
        return Draft(parsed.answer, valid, dropped)

    def finish(
        self,
        question: str,
        language: str,
        context_chunks: dict[str, list[Chunk]],
        draft: Draft,
        start: float,
        steps: list[str] | None = None,
        rewritten_query: str | None = None,
    ) -> Answer:
        """Turn a checked draft into the API response."""
        citations = [
            Citation(id=c, label=context_chunks[c][0].heading, url=eurlex_url(c, language))
            for c in draft.citations
        ]
        return Answer(
            question=question,
            lang=language,
            answer=draft.answer,
            citations=citations,
            refused=draft.refusal is not None,
            refusal_reason=draft.refusal,
            retrieved=list(context_chunks),
            dropped_citations=draft.dropped,
            model=self.llm.model,
            latency_ms=int((self._clock() - start) * 1000),
            steps=steps or [],
            rewritten_query=rewritten_query,
        )

    def answer(self, question: str, lang: str | None = None) -> Answer:
        start = self._clock()
        language = self.language(question, lang)
        context_chunks = self.retrieve(question, language)
        draft = self.draft(question, language, context_chunks)
        return self.finish(question, language, context_chunks, draft, start)
