# ADR 0003: Local CPU embeddings and hybrid retrieval

- Status: accepted
- Date: 2026-12-20

## Context

Step 2 needs dense retrieval that works across German and English, costs nothing, needs no
API key in CI, and runs on a laptop CPU. The roadmap first assumed the Gemini embedding API.
The corpus is small: about 1,700 (EN) and 1,900 (DE) chunks.

## Decision

1. **Embeddings:** `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions)
   through **fastembed** (ONNX Runtime, no PyTorch). It is multilingual, so a German query and
   an English passage land near each other.
2. **Index:** a NumPy matrix of normalised vectors with brute-force cosine similarity
   (one matrix multiply). It is cached on disk under `data/index/`, keyed by a SHA-256 of the
   model name and the chunk texts, so a change to either rebuilds it.
3. **Hybrid:** BM25 and dense rankings are merged with **Reciprocal Rank Fusion** (k = 60).
4. **Unit tests** use a deterministic `HashingEmbedder`, so CI never downloads a model.

## Consequences

- €0, no key, no network at query time once the model (about 220 MB) is cached.
- Measured on the dev set: hybrid Recall@5 0.885, against 0.750 for BM25 and 0.808 for dense.
- MiniLM truncates input at 128 tokens, which is why chunks stay near 700 characters.
- A vector database would only add operations work at this size. Reconsider above about
  1 million vectors, or when filtering and updates are needed (pgvector or Qdrant then).
- A stronger model (multilingual-e5, or the Gemini embedding API) can be swapped in behind the
  `Embedder` protocol and compared with the same `copilot-retrieval compare` command.
