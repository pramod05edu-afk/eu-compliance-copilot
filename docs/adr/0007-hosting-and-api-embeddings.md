# ADR 0007: Free hosting on Render, with embeddings from an API (Jina AI)

- Status: accepted
- Date: 2026-12-27
- Changes: ADR 0003 (local embeddings) for production; ADR 0006 (image contents)

## Context

The plan was Azure Container Apps through Azure for Students. That failed: Microsoft's academic
verification does not know the SRH email domain ("Your email domain is not currently registered"),
and the only other method is a school-issued code. The project budget is €0 with no credit card,
and the $50 Google Cloud credits are reserved for a course project.

Options checked on 2026-12-27:

| Option | Result |
|---|---|
| Hugging Face Spaces (Docker) | Creating a Docker or Gradio Space now needs a paid PRO plan |
| Koyeb, Fly.io, Cloud Run, Oracle | Need a card (Koyeb places a hold) |
| Render free web service | No card, 512 MB RAM, 0.1 CPU, sleeps after 15 min idle |

The Step 4b image peaked at **690 MB** and was killed (exit 137) under a 512 MB limit. The local
embedding model alone took about 575 MB once loaded by ONNX Runtime.

We tried to keep the local model: the int8 build published by sentence-transformers
(`onnx/model_quint8_avx2.onnx`, 118 MB instead of 235 MB) still peaked at 541 MB, **and the eval
gate failed it** (MRR 0.744 vs 0.773 baseline, a drop of 0.030 against a tolerance of 0.020).

## Decision

1. **Host on Render's free web service**, deploying the image CI already built and tested.
   CI calls Render's deploy hook with `imgURL=<image>@<digest>`, so Render runs exactly those bytes.
2. **Embed with Jina AI's API** (`jina-embeddings-v3`, 1024 dimensions, multilingual incl.
   German, task types `retrieval.passage` / `retrieval.query`) instead of a local model.
   Providers tried on 2026-12-28:
   - **Gemini** (`gemini-embedding-001`, still supported in the code): the free tier counts
     **every text in a batch as one request**, at 100 per minute and 1,000 per day. The ~3,700 corpus chunks
     would take four days.
   - **Mistral**: the free plan no longer includes API access ("You need a subscription").
   - **Jina**: a free key (no card) has 10M tokens, one-off, at 100 requests and 100k tokens per
     minute, and a batch counts as one request. The corpus (~700k tokens) takes about 8 minutes.
     Free-key models are licensed for non-commercial use only, which fits a portfolio demo.

   The corpus vectors are built once (CI cache + Docker build secret) and baked into the image,
   so at runtime each question costs one small embedding call.
3. **Degrade, don't fail.** If the embedding call fails, dense search returns nothing and hybrid
   search falls back to BM25 alone. A logged warning records it.
4. **Keep the local model as an option** (`uv sync --extra local`, `EMBEDDING_MODEL=...MiniLM...`)
   for offline work and comparisons. It is not installed in the production image.
5. **Verify every deploy.** `/health` reports the commit (`GIT_SHA` baked in at build time). The
   deploy job waits until the live service reports the new commit, then runs a smoke test:
   `/ready`, a 422 on an over-long question, and one real question that must cite AI Act Art. 5.

## Consequences

- Image: **385 MB** (was 1.05 GB). RAM: **about 85 MB** (was 690 MB). Ready in about 26 s at
  0.1 CPU. CI's smoke test now runs the container with a 512 MB limit to keep it that way.
- A second external dependency (Jina) and a second free key. The 10M free tokens are one-off: each full corpus re-embed costs ~0.7M, and a question ~20 tokens. Free-tier terms can change; the
  BM25 fallback keeps the service answering if they do.
- The eval gate needs `EMBEDDING_API_KEY` as a repository secret (and a Dependabot secret, so
  Dependabot PRs can run it). The corpus is re-embedded only when the index cache misses.
- The baseline was re-measured with the new embedder. Golden-set hybrid Recall@5 went from 0.893 to **0.979**
  (EN 0.923 → 0.971, DE 0.806 → 1.000) and MRR from 0.773 to **0.842**, so the move also improved quality.
- Render free sleeps after 15 minutes without traffic; the first request after that takes about a
  minute. Acceptable for a portfolio demo; the README says so.
- Questions are sent to Jina's API. The corpus is public law text and the demo is anonymous,
  but the README states it. A company deployment would use a paid tier with a data agreement.
- Moving to Azure later stays simple: same image, same `/health` and smoke test; only the deploy
  step changes.
