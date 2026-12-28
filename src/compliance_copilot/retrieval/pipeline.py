"""Builds the retrievers from the processed corpus. Shared by the retrieval and eval CLIs."""

from pathlib import Path

from compliance_copilot.config import get_settings
from compliance_copilot.ingest.parse import read_jsonl
from compliance_copilot.ingest.sources import REGULATIONS
from compliance_copilot.retrieval.base import Retriever
from compliance_copilot.retrieval.bm25 import BM25Retriever
from compliance_copilot.retrieval.chunking import Chunk, chunk_all
from compliance_copilot.retrieval.dense import DenseRetriever
from compliance_copilot.retrieval.embeddings import (
    DEFAULT_MODEL,
    Embedder,
    FastEmbedEmbedder,
    GeminiEmbedder,
    HashingEmbedder,
    JinaEmbedder,
)
from compliance_copilot.retrieval.hybrid import HybridRetriever

# "rrf" is plain fusion (Step 2); "hybrid" adds the recital weight (Step 3) and is what we ship.
METHODS = ("bm25", "dense", "rrf", "hybrid")
DEFAULT_EMBEDDER = DEFAULT_MODEL


def load_chunks(data_dir: Path, lang: str) -> list[Chunk]:
    """All chunks of every regulation in one language."""
    provisions = []
    for regulation in REGULATIONS:
        provisions.extend(read_jsonl(data_dir / "processed" / f"{regulation.key}_{lang}.jsonl"))
    return chunk_all(provisions)


def build_retrievers(data_dir: Path, lang: str, embedder: Embedder) -> dict[str, Retriever]:
    """Every method over one language, sharing the same BM25 and dense indexes."""
    chunks = load_chunks(data_dir, lang)
    bm25 = BM25Retriever(chunks, lang)
    dense = DenseRetriever(chunks, embedder, cache_dir=data_dir / "index")
    return {
        "bm25": bm25,
        "dense": dense,
        "rrf": HybridRetriever([bm25, dense], kind_weights=None, name="rrf"),
        "hybrid": HybridRetriever([bm25, dense]),
    }


def make_embedder(name: str) -> Embedder:
    """``"hashing"``: fast test embedder. ``"jina-..."`` / ``"gemini-..."``: an embedding
    API (key from EMBEDDING_API_KEY). Anything else: a local fastembed model."""
    if name == "hashing":
        return HashingEmbedder()
    secret = get_settings().embedding_api_key
    key = secret.get_secret_value() if secret else None
    if name.startswith("jina-"):
        return JinaEmbedder(name, key)
    if name.startswith("gemini-"):
        return GeminiEmbedder(name, key)
    return FastEmbedEmbedder(name)
