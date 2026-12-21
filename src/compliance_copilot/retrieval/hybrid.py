"""Hybrid search with Reciprocal Rank Fusion (RRF), plus a provision-kind weight.

RRF combines rankings, not scores: score(d) = sum over retrievers of 1 / (k + rank(d)).
BM25 scores and cosine similarities are on different scales, and RRF doesn't care.
k = 60 comes from the original paper (Cormack et al., 2009) and is rarely tuned.

Kind weights fix the main error found in Step 2: recitals (non-binding background text)
often outrank the article that actually answers the question. Multiplying recital scores by
0.5 after fusion keeps them findable, but behind a comparably good article or annex.
The weight was tuned on the dev set only and then confirmed once on the golden set.
"""

from collections.abc import Mapping

from compliance_copilot.retrieval.base import Hit, Retriever

DEFAULT_KIND_WEIGHTS: Mapping[str, float] = {"art": 1.0, "anx": 1.0, "rct": 0.5}


def reciprocal_rank_fusion(rankings: list[list[Hit]], k: int = 60) -> list[Hit]:
    """Fuse several ranked lists of hits into one, best first."""
    scores: dict[str, float] = {}
    chunks = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[hit.chunk.id] = scores.get(hit.chunk.id, 0.0) + 1.0 / (k + rank)
            chunks[hit.chunk.id] = hit.chunk
    ordered = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)
    return [Hit(chunks[chunk_id], scores[chunk_id]) for chunk_id in ordered]


def apply_kind_weights(hits: list[Hit], weights: Mapping[str, float]) -> list[Hit]:
    """Multiply each score by the weight of its provision kind (default 1.0) and re-sort."""
    weighted = [Hit(h.chunk, h.score * weights.get(h.chunk.kind, 1.0)) for h in hits]
    return sorted(weighted, key=lambda hit: hit.score, reverse=True)


class HybridRetriever:
    """Runs several retrievers, fuses their rankings with RRF, then applies kind weights."""

    def __init__(
        self,
        retrievers: list[Retriever],
        depth: int = 50,
        rrf_k: int = 60,
        kind_weights: Mapping[str, float] | None = DEFAULT_KIND_WEIGHTS,
        name: str = "hybrid",
    ) -> None:
        self.retrievers = retrievers
        self.depth = depth  # how many hits to take from each retriever before fusing
        self.rrf_k = rrf_k
        self.kind_weights = kind_weights  # None = plain RRF
        self.name = name

    def search(self, query: str, k: int = 10) -> list[Hit]:
        rankings = [r.search(query, k=self.depth) for r in self.retrievers]
        fused = reciprocal_rank_fusion(rankings, k=self.rrf_k)
        if self.kind_weights:
            fused = apply_kind_weights(fused, self.kind_weights)
        return fused[:k]
