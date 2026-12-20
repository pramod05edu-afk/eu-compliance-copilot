"""Embedding models behind one small interface, so the provider is a config choice.

- ``FastEmbedEmbedder``: a multilingual model that runs locally on CPU (ONNX, no
  GPU, no API key). Used for development, evaluation and CI.
- ``HashingEmbedder``: deterministic and dependency-free, for fast unit tests only.
"""

import hashlib
import re
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

Matrix = NDArray[np.float32]


class Embedder(Protocol):
    """Turns texts into L2-normalised vectors (so a dot product is cosine similarity)."""

    name: str

    def embed(self, texts: list[str]) -> Matrix: ...


def normalize(matrix: Matrix) -> Matrix:
    """Scale every row to length 1."""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return (matrix / np.where(norms == 0, 1, norms)).astype(np.float32)


class FastEmbedEmbedder:
    """Local CPU embedding model via fastembed (downloads ~220 MB once, then cached)."""

    def __init__(self, model: str = DEFAULT_MODEL, batch_size: int = 64) -> None:
        from fastembed import TextEmbedding  # imported lazily: heavy, not needed by tests

        self.name = model
        self._model = TextEmbedding(model)
        self._batch_size = batch_size

    def embed(self, texts: list[str]) -> Matrix:  # pragma: no cover - needs the model
        vectors = list(self._model.embed(texts, batch_size=self._batch_size))
        return normalize(np.asarray(vectors, dtype=np.float32))


class HashingEmbedder:
    """Bag of hashed words. Not semantic at all: only for testing the plumbing."""

    def __init__(self, dim: int = 256) -> None:
        self.name = f"hashing-{dim}"
        self.dim = dim

    def embed(self, texts: list[str]) -> Matrix:
        matrix = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"\w+", text.lower()):
                bucket = int(hashlib.md5(word.encode(), usedforsecurity=False).hexdigest(), 16)
                matrix[row, bucket % self.dim] += 1.0
        return normalize(matrix)
