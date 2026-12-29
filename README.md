# EU Compliance Copilot

[![CI](https://github.com/pramod05edu-afk/eu-compliance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/pramod05edu-afk/eu-compliance-copilot/actions/workflows/ci.yml)

A bilingual (German / English) assistant that answers questions about EU product
regulations (EU AI Act and Cyber Resilience Act) with exact article citations.
Its quality is measured by an evaluation suite that runs on every pull request,
and every merge to `main` is deployed automatically and smoke-tested.

**Live demo:** https://eu-compliance-copilot.onrender.com (free plan: the first request after 15 idle minutes takes about a minute)

> Research demo, not legal advice.

> Status: **v0.1.0 deployed** (Steps 0-4 done). Next: Step 5, agent + MCP server. See [docs/ROADMAP.md](docs/ROADMAP.md) for the full plan.

## Quick start

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # create .venv and install locked dependencies
uv run pre-commit install    # run lint/format checks on every commit
uv run copilot-ingest all    # download AI Act + CRA (DE/EN) and build data/manifest.json
uv run copilot-ingest verify # check the data matches the committed manifest
uv run copilot-retrieval compare   # Recall@5 of BM25, dense and hybrid on the dev set
uv run copilot-retrieval search "Welche KI-Praktiken sind verboten?" --lang de
uv run copilot-eval report         # all methods on the 80-question golden set, plus misses
uv run copilot-eval gate           # what CI runs: fails if quality drops below the baseline
uv run pytest                # run the test suite

# Keys (both free, no card): copy .env.example to .env and set
#   EMBEDDING_API_KEY (Jina AI, jina.ai/api-key) and LLM_API_KEY (Groq, console.groq.com)
uv run copilot-ask "Which AI practices are prohibited?"
uv run uvicorn compliance_copilot.api.main:app --reload   # UI at http://127.0.0.1:8000
```

### Docker

```bash
docker build --secret id=embedding_api_key,env=EMBEDDING_API_KEY -t compliance-copilot .
docker run --rm -p 8000:8000 --env-file .env compliance-copilot
# or the image CI publishes on every merge to main:
docker run --rm -p 8000:8000 --env-file .env ghcr.io/pramod05edu-afk/eu-compliance-copilot:main
```

The image contains the verified corpus and the dense index (no local model). It runs as a non-root
user, calls only the LLM and embedding APIs, is 385 MB, and uses about 85 MB of RAM.
See [ADR 0006](docs/adr/0006-container-image.md) and [ADR 0007](docs/adr/0007-hosting-and-api-embeddings.md).

## Deployment

```
PR ──> quality-checks, eval-gate, docker-build (512 MB smoke test)   all required
merge to main ──> image pushed to GHCR ──> Render deploy hook (pinned digest)
              ──> wait until /health shows the new commit ──> smoke test: /ready, 422, one real answer
```

- Host: Render free web service (no card). Secrets live in Render and GitHub, never in the repo.
- Every deploy is verified: the job fails if the new commit isn't live within 15 minutes or the
  live service can't answer "Which AI practices are prohibited?" with a citation of AI Act Art. 5.
- Rollback: revert the PR; the merge deploys the previous code. Or redeploy an older image from Render.
- Questions are embedded with Jina AI's embedding API and answered by Groq, both on free tiers.

## Project layout

```
src/compliance_copilot/   application code (src layout)
  api/                    FastAPI service: /ask, /health, one HTML page, rate limiting
  answer/                 grounded prompt, citation check, refusals
  llm/                    one small client for any OpenAI-compatible API (Groq by default)
  ingest/                 download, parse and manifest for the regulations
  retrieval/              chunking, BM25, dense (API or local embeddings) and hybrid search
  evaluation/             labelled questions and retrieval metrics
data/eval/dev.jsonl       26 dev questions for tuning (EN + DE)
data/eval/golden.jsonl    80 held-out golden questions (60 EN, 20 DE, 10 unanswerable)
data/eval/baseline.json   metrics the CI eval gate compares against
data/manifest.json        source URLs, SHA-256 hashes and counts of the corpus
deploy/smoke_test.py      post-deploy smoke test (standard library only)
tests/                    pytest tests
docs/                     roadmap, step guides, architecture decision records
.github/                  CI workflow, PR and issue templates, Dependabot
```

## Corpus

| Regulation | Articles | Recitals | Annexes | Languages |
|------------|----------|----------|---------|-----------|
| AI Act (EU 2024/1689) | 113 | 180 | 13 | EN, DE |
| Cyber Resilience Act (EU 2024/2847) | 71 | 130 | 8 | EN, DE |

Texts come from the EU Publications Office (Cellar API). See [ADR 0002](docs/adr/0002-data-sourcing-and-lineage.md).

## Retrieval results

Golden set (held out, never used for tuning): 80 questions, 70 answerable (52 EN, 18 DE),
labelled with the provision ids that answer them. Recall counts provisions, which is what the
copilot cites, rather than chunks.

| Method | Recall@5 EN (n=52) | Recall@5 DE (n=18) | Recall@5 all | MRR@10 |
|---|---|---|---|---|
| BM25 | 0.808 | 0.806 | 0.807 | 0.624 |
| Dense (multilingual MiniLM, CPU) | 0.721 | 0.639 | 0.700 | 0.480 |
| RRF (BM25 + dense) | 0.865 | 0.722 | 0.829 | 0.646 |
| **Hybrid (RRF + recital weight 0.5)** | **0.923** | **0.806** | **0.893** | **0.773** |

The recital weight was tuned on the 26-question dev set and checked once on the golden set.
Every pull request runs the **eval gate**: CI fails if hybrid Recall@5 or MRR drops by more than
0.02 against [`data/eval/baseline.json`](data/eval/baseline.json).
See [ADR 0003](docs/adr/0003-local-embeddings-and-hybrid-retrieval.md) and
[ADR 0004](docs/adr/0004-golden-set-and-eval-gate.md).

## How an answer is made

1. **Retrieve:** hybrid search in the question's language (detected automatically).
2. **Select context:** the top 6 provisions, at most 2 chunks each, about 1,500 tokens.
3. **Generate:** the LLM must return JSON `{answerable, answer, citations}`. With a strict schema, the
   allowed citations are an `enum` of the provision ids we sent, so the model cannot invent one.
4. **Check:** citations that weren't retrieved are dropped. With no valid citation, or if the
   model says the context doesn't cover the question, the API **refuses** instead of guessing.

For 65 of the 70 answerable golden questions (93%), the context sent to the model contains a correct provision.
See [ADR 0005](docs/adr/0005-grounded-answers-and-llm-provider.md).

## Development workflow

See [CONTRIBUTING.md](CONTRIBUTING.md): GitHub Flow, Conventional Commits, PR checklist.

## License

MIT
