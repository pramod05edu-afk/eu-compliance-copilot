"""Hybrid search with Reciprocal Rank Fusion (RRF).

RRF combines rankings, not scores: score(d) = sum over retrievers of 1 / (k + rank(d)).
BM25 scores and cosine similarities are on different scales, and RRF doesn't care.
k = 60 comes from the original paper (Cormack et al., 2009) and is rarely tuned.
"""

from compliance_copilot.retrieval.base import Hit, Retriever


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


class HybridRetriever:
    """Runs several retrievers and fuses their rankings with RRF."""

    name = "hybrid"

    def __init__(self, retrievers: list[Retriever], depth: int = 50, rrf_k: int = 60) -> None:
        self.retrievers = retrievers
        self.depth = depth  # how many hits to take from each retriever before fusing
        self.rrf_k = rrf_k

    def search(self, query: str, k: int = 10) -> list[Hit]:
        rankings = [r.search(query, k=self.depth) for r in self.retrievers]
        return reciprocal_rank_fusion(rankings, k=self.rrf_k)[:k]
