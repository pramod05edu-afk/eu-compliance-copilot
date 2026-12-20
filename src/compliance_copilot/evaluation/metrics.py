"""Retrieval metrics, computed on provision ids (what we cite), not on chunks."""


def recall_at_k(retrieved: list[str], relevant: list[str], k: int) -> float:
    """Share of the relevant provisions that appear in the top k results."""
    if not relevant:
        raise ValueError("recall is undefined without relevant items")
    top = set(retrieved[:k])
    return sum(item in top for item in relevant) / len(relevant)


def reciprocal_rank(retrieved: list[str], relevant: list[str]) -> float:
    """1 / rank of the first relevant result (0 if none). Averaged over questions = MRR."""
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant:
            return 1.0 / rank
    return 0.0


def mean(values: list[float]) -> float:
    """Arithmetic mean; 0.0 for an empty list."""
    return sum(values) / len(values) if values else 0.0
