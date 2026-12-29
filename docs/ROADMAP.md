# EU Compliance Copilot: Project Roadmap

A bilingual (German / English) assistant that answers questions about the **EU AI Act**
and the **Cyber Resilience Act** with exact article citations. An evaluation suite
checks its quality on every pull request, and every merge is deployed (Render free tier; Azure was the plan, see ADR 0007).

- **Effort:** about 78 hours over 7 weeks (14 Dec 2026 to 31 Jan 2027), finished before the February exams.
- **Running cost:** €0 target, no credit card (free tiers only).
- **Apply from:** Step 4 (`v0.1.0`, mid-January), when a public URL answers with citations.

**What it proves to an employer:** you can ship an LLM system that is tested, measured,
deployed and maintained the way a company team works.

---

## Tools: what's in, what waits

Each tool is in because a job ad asks for it or because the system can't run without it.

| Area | In this project | Why |
|------|-----------------|-----|
| Code quality | Python 3.12, uv, ruff, mypy (basic mode), pytest, pre-commit | Basic for any job; CI runs them |
| CI/CD | GitHub Actions, GitHub Container Registry | CI/CD gap |
| Retrieval | rank-bm25, NumPy vector index, multilingual MiniLM embeddings on CPU via fastembed (ADR 0003) | Core of the system; no vector DB needed for a few thousand chunks |
| LLM | Groq or Gemini behind one client class, Pydantic structured output | Provider abstraction is a common interview topic |
| Agent | LangGraph (small graph), MCP Python SDK | Agents and MCP gap |
| Serving | FastAPI + one simple HTML page, Docker | Already on CV, now used properly |
| Cloud | Render free web service, deployed from GHCR by CI (changed from Azure Container Apps in Step 4c, ADR 0007: Azure for Students couldn't verify SRH) | Same image would run on Azure; only the deploy step changes |
| Monitoring | Structured JSON logs, Langfuse (Hobby plan) | Observability gap |

**Waiting for later projects:** Databricks, PySpark, Power BI, n8n, GitLab CI, OpenCV/Kalman
tracking, OpenTelemetry, mypy strict mode, Streamlit, a vector database.

## Architecture

```
  ┌──────────────────────────────── GitHub ────────────────────────────────┐
  │ PR  → CI: ruff · mypy · pytest · EVAL GATE (Recall@5) · docker build    │
  │ tag → CD: build → GHCR → az login (OIDC, no secrets) → Container Apps   │
  │          → smoke test GET /health                                       │
  └─────────────────────────────────────────────────────────────────────────┘

 EUR-Lex (DE+EN) ──▶ ingest: split by Article/Recital ──▶ manifest (SHA-256)
                                   │  (runs once in CI; index baked into image)
                                   ▼
                     BM25 index + NumPy embedding matrix
                                   │
 Browser (HTML page) ─┐            ▼
                      ├─▶ FastAPI ──▶ LangGraph: route → retrieve → answer → verify → retry once
 MCP client ──────────┘   (rate limit,            │
  (search_articles,        input caps)            ▼
   get_article)                         Groq / Gemini (Pydantic output with citations)
                                   │
                    JSON logs · Langfuse traces (cost, latency per request)
```

The live service only embeds the **question**. The corpus is embedded at build time.

## Steps

Each step is one GitHub issue, one branch and one PR. A step is done only when its
"done when" check is true. Send that check for review before starting the next step.
Every step has a guide in `docs/steps/` with concepts, trade-offs and interview questions.

| # | Step | Hours | Done when |
|---|------|-------|-----------|
| 0 | **Foundation:** repo, uv, ruff, mypy, pytest, pre-commit, CI on every PR, protected main, PR template | 5 | A test PR runs CI green and merges by squash |
| 1 | **Ingestion:** download AI Act and CRA (DE + EN) from EUR-Lex, split by Article and Recital, data manifest with SHA-256 hashes | 10 | Every article exists in both languages with the same ID; a test checks the counts |
| 2 | **Retrieval:** BM25 baseline, then dense embeddings, then hybrid with reciprocal-rank fusion | 10 | One command prints Recall@5 for BM25, dense and hybrid side by side |
| 3 | **Golden set + eval gate:** 80 questions (60 EN, 20 DE; 10 unanswerable), labelled by article ID; CI fails if Recall@5 drops | 12 | A PR that breaks retrieval turns CI red |
| 4 | **Answers + first deploy:** grounded prompt, Pydantic output with citations, citation check, refusals; **rate limiting + input length caps**; Docker image to GHCR; **continuous deploy to Render** (pinned image digest), tag `v0.1.0`; **post-deploy smoke test**; free plan sleeps when idle | 17 | A public URL answers a question with a correct article citation, and the deploy job's smoke test is green |
| 5 | **Agent + MCP** (two PRs): 5a LangGraph route, retrieve, answer, verify, rewrite the query and retry once (fixes "chatbot" → Art. 50); 5b MCP server with `search_articles` and `get_article` | 10 | Claude Desktop or MCP Inspector calls your tools and gets articles back |
| 6 | **Quality and monitoring:** LLM-as-judge for faithfulness on 30 answers you also label (Cohen's κ); prompt-injection tests; Langfuse traces with cost and latency per request | 8 | README shows judge agreement, and a Langfuse screenshot shows a full trace |
| 7 | **Release:** v1.0.0, CHANGELOG, README results table, architecture picture, 2-minute demo video, CV and LinkedIn update | 6 | CV line and demo video are live |

**Total:** about 78 hours. The three additions (rate limiting, keyless deploy + smoke test, mypy) add about 3 hours.

## Schedule

Start 14 December. The Christmas break carries the heavy weeks (steps 1 to 3). If January
gets busy, steps 5 and 6 slide to the break after exams; `v0.1.0` is already enough to apply with.

## How we work (company style)

- `main` is protected: PRs only, CI must be green, squash merge, branches deleted after merge.
- **GitHub Flow** with branch prefixes `feat/ fix/ chore/ docs/ ci/ test/`.
- **Conventional Commits** (`feat: add BM25 retriever`).
- Every PR links its issue (`Closes #12`) and fills the template.
- Milestones: `M1 – Evaluated retrieval (0-3)`, `M2 – Deployed copilot (4-5)`, `M3 – Quality & release (6-7)`.
- Semantic version tags; short ADRs in `docs/adr/` for real decisions.

## Running cost: €0, no credit card

| Need | Free option | Limit to design around |
|------|-------------|------------------------|
| CI/CD, registry | GitHub Actions + GHCR (public repo) | None that matter here |
| Hosting | Render free web service (no card) | 512 MB RAM, 0.1 CPU, sleeps after 15 min idle (~1 min cold start) |
| Logs | Log Analytics (default with Container Apps) | Billed per GB: set a daily cap or disable it, and use Langfuse instead |
| Later option | Azure Container Apps, if SRH gets registered for Azure for Students | Same image; add a GitHub OIDC deploy step |
| LLM | Groq or Gemini free tier | Rate limits: cache answers, rate-limit the public endpoint, run the judge by hand |
| Embeddings | Jina AI embedding API (since Step 4c); local MiniLM as an option | Corpus embedded once (CI cache), one call per question; BM25 fallback |
| Tracing | Langfuse Hobby plan | Monthly event quota |

## Risks

- **German at A1:** labels are article IDs (identical in both languages). A German-speaking classmate checks the 20 German questions, and the README says so.
- **February exams:** steps 0 to 4 are the core. Steps 5 and 6 can move to the semester break.
- **Free tiers change:** LLM and embedding clients sit behind one interface, so switching providers is a config change.
- **Legal answers:** the UI and README state this is a research demo, not legal advice.
- **Public URL abuse:** rate limiting and input caps protect the free LLM quota.
