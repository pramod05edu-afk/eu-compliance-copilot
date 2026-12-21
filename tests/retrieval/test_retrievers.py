from pathlib import Path

import numpy as np
import pytest

from compliance_copilot.retrieval.base import Hit, top_provisions
from compliance_copilot.retrieval.bm25 import BM25Retriever
from compliance_copilot.retrieval.chunking import Chunk
from compliance_copilot.retrieval.dense import DenseRetriever, fingerprint, load_or_build_matrix
from compliance_copilot.retrieval.embeddings import HashingEmbedder, normalize
from compliance_copilot.retrieval.hybrid import (
    HybridRetriever,
    apply_kind_weights,
    reciprocal_rank_fusion,
)


def test_bm25_finds_keyword_match(chunks: list[Chunk]) -> None:
    hits = BM25Retriever(chunks, "en").search("prohibited practices", k=3)
    assert hits[0].chunk.provision_id == "ai_act:art:5"
    assert all(h.score > 0 for h in hits)


def test_bm25_returns_nothing_for_unknown_words(chunks: list[Chunk]) -> None:
    assert BM25Retriever(chunks, "en").search("zebra", k=3) == []


def test_normalize_gives_unit_rows_and_keeps_zero_rows() -> None:
    out = normalize(np.array([[3.0, 4.0], [0.0, 0.0]], dtype=np.float32))
    assert np.allclose(out[0], [0.6, 0.8])
    assert np.allclose(out[1], [0.0, 0.0])


def test_dense_ranks_identical_text_first(chunks: list[Chunk]) -> None:
    retriever = DenseRetriever(chunks, HashingEmbedder())
    hits = retriever.search(chunks[2].search_text, k=2)
    assert hits[0].chunk.id == chunks[2].id
    assert hits[0].score == pytest.approx(1.0, abs=1e-5)


def test_dense_cache_is_written_then_reused(chunks: list[Chunk], tmp_path: Path) -> None:
    embedder = HashingEmbedder()
    first = load_or_build_matrix(chunks, embedder, tmp_path)
    assert len(list(tmp_path.glob("*.npy"))) == 1

    class Exploding(HashingEmbedder):
        def embed(self, texts: list[str]) -> np.ndarray:
            raise AssertionError("cache should have been used")

    second = load_or_build_matrix(chunks, Exploding(), tmp_path)
    assert np.array_equal(first, second)


def test_fingerprint_changes_with_model_and_text(chunks: list[Chunk]) -> None:
    assert fingerprint(chunks, "a") != fingerprint(chunks, "b")
    assert fingerprint(chunks, "a") != fingerprint(chunks[:-1], "a")


def test_rrf_rewards_agreement(chunks: list[Chunk]) -> None:
    a, b, c = chunks[:3]
    fused = reciprocal_rank_fusion([[Hit(a, 9), Hit(b, 8)], [Hit(b, 0.9), Hit(c, 0.8)]])
    assert [h.chunk.id for h in fused][0] == b.id  # b is in both lists


def test_hybrid_combines_retrievers(chunks: list[Chunk]) -> None:
    hybrid = HybridRetriever(
        [BM25Retriever(chunks, "en"), DenseRetriever(chunks, HashingEmbedder())]
    )
    hits = hybrid.search("penalties fines", k=2)
    assert hits[0].chunk.provision_id == "ai_act:art:99"
    assert len(hits) == 2


def test_top_provisions_deduplicates_chunks(chunks: list[Chunk]) -> None:
    a = chunks[0]
    second_chunk = a.model_copy(update={"id": a.provision_id + "#1"})
    hits = [Hit(a, 3), Hit(second_chunk, 2), Hit(chunks[1], 1)]
    assert top_provisions(hits, k=5) == [a.provision_id, chunks[1].provision_id]


def test_chunk_kind_comes_from_provision_id(chunks: list[Chunk]) -> None:
    assert [c.kind for c in chunks] == ["art", "art", "art", "rct"]


def test_kind_weights_push_recitals_down(chunks: list[Chunk]) -> None:
    recital, article = chunks[3], chunks[0]
    hits = [Hit(recital, 1.0), Hit(article, 0.8)]
    weighted = apply_kind_weights(hits, {"rct": 0.5})
    assert [h.chunk.id for h in weighted] == [article.id, recital.id]
    assert weighted[1].score == pytest.approx(0.5)


def test_hybrid_without_kind_weights_is_plain_rrf(chunks: list[Chunk]) -> None:
    bm25 = BM25Retriever(chunks, "en")
    plain = HybridRetriever([bm25], kind_weights=None, name="rrf")
    assert plain.name == "rrf"
    assert plain.search("innovation", k=1)[0].chunk.kind == "rct"
