"""Dense (embedding) retriever with an on-disk cache of the chunk vectors."""

import hashlib
import json
import logging
from pathlib import Path

import numpy as np

from compliance_copilot.retrieval.base import Hit
from compliance_copilot.retrieval.chunking import Chunk
from compliance_copilot.retrieval.embeddings import Embedder, EmbeddingError, Matrix

logger = logging.getLogger(__name__)


def fingerprint(chunks: list[Chunk], model: str) -> str:
    """Hash of the model name and all chunk texts: changes whenever the index must be rebuilt."""
    digest = hashlib.sha256(model.encode())
    for chunk in chunks:
        digest.update(chunk.id.encode())
        digest.update(chunk.search_text.encode())
    return digest.hexdigest()


def load_or_build_matrix(chunks: list[Chunk], embedder: Embedder, cache_dir: Path | None) -> Matrix:
    """Embed all chunks, reusing a cached matrix if the fingerprint matches."""
    if cache_dir is None:
        return embedder.embed([c.search_text for c in chunks])

    key = fingerprint(chunks, embedder.name)
    vectors_path, meta_path = cache_dir / f"{key[:16]}.npy", cache_dir / f"{key[:16]}.json"
    if vectors_path.exists() and meta_path.exists():
        if json.loads(meta_path.read_text())["fingerprint"] == key:
            return np.load(vectors_path)

    matrix = embedder.embed([c.search_text for c in chunks])
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.save(vectors_path, matrix)
    meta = {"fingerprint": key, "model": embedder.name, "chunks": len(chunks)}
    meta_path.write_text(json.dumps(meta))
    return matrix


class DenseRetriever:
    """Cosine similarity between the query vector and every chunk vector (brute force).

    A few thousand chunks x 384 dimensions is a ~4 MB matrix, and one matrix-vector
    product takes about a millisecond, so no vector database is needed at this size.
    """

    name = "dense"

    def __init__(self, chunks: list[Chunk], embedder: Embedder, cache_dir: Path | None = None):
        self.chunks = chunks
        self.embedder = embedder
        self.matrix = load_or_build_matrix(chunks, embedder, cache_dir)

    def search(self, query: str, k: int = 10) -> list[Hit]:
        try:
            query_vector = self.embedder.embed_query(query)
        except EmbeddingError as err:
            # Degrade instead of failing the request: hybrid search then uses BM25 alone.
            logger.warning("dense search skipped: %s", err)
            return []
        scores = self.matrix @ query_vector
        best = np.argsort(-scores)[:k]
        return [Hit(self.chunks[i], float(scores[i])) for i in best]
