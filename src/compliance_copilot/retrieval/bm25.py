"""BM25 keyword retriever: the baseline every other method has to beat."""

import numpy as np
from rank_bm25 import BM25Okapi

from compliance_copilot.retrieval.base import Hit
from compliance_copilot.retrieval.chunking import Chunk
from compliance_copilot.retrieval.text import tokenize


class BM25Retriever:
    """Okapi BM25 over the chunks of one language."""

    name = "bm25"

    def __init__(self, chunks: list[Chunk], lang: str, k1: float = 1.5, b: float = 0.75) -> None:
        self.chunks = chunks
        self.lang = lang
        self._bm25 = BM25Okapi([tokenize(c.search_text, lang) for c in chunks], k1=k1, b=b)

    def search(self, query: str, k: int = 10) -> list[Hit]:
        tokens = tokenize(query, self.lang)
        if not tokens:
            return []
        scores = np.asarray(self._bm25.get_scores(tokens))
        best = np.argsort(-scores)[:k]
        return [Hit(self.chunks[i], float(scores[i])) for i in best if scores[i] > 0]
