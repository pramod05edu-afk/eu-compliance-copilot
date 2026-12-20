# Step 2: Retrieval (BM25, dense, hybrid)

**Goal:** given a question in German or English, find the articles, recitals and annexes that
answer it, and **measure** how well three methods do it.

**Time:** about 12 hours. **Branch:** `feat/retrieval`. **Milestone:** M1 – Evaluated retrieval.

**Done when:** one command prints Recall@5 for BM25, dense and hybrid side by side.

---

## 1. What we built

```
data/processed/*.jsonl ──► chunking ──► BM25 index        ─┐
                                   └──► embeddings + NumPy ─┴─► RRF fusion ──► top provisions
data/eval/dev.jsonl ───────────────────────────────────────────► Recall@5, MRR ──► table
```

| File | What it does |
|------|--------------|
| `retrieval/chunking.py` | Splits each provision into chunks of about 700 characters on paragraph boundaries. Every chunk keeps a heading such as `AI Act Article 5 – Prohibited AI practices` |
| `retrieval/text.py` | Tokeniser for BM25: lower-case, remove stop words, Snowball stemming (English or German) |
| `retrieval/bm25.py` | Keyword search with `rank-bm25` (Okapi BM25) |
| `retrieval/embeddings.py` | `Embedder` protocol, the real `FastEmbedEmbedder` (multilingual MiniLM on CPU), and a `HashingEmbedder` for tests |
| `retrieval/dense.py` | Embeds all chunks once, caches the matrix in `data/index/`, and searches by cosine similarity |
| `retrieval/hybrid.py` | Merges rankings with Reciprocal Rank Fusion |
| `retrieval/base.py` | `Hit`, the `Retriever` protocol, and `top_provisions` (chunks → unique provision ids) |
| `retrieval/cli.py` | `copilot-retrieval compare` and `copilot-retrieval search` |
| `evaluation/metrics.py` | `recall_at_k`, `reciprocal_rank`, `mean` |
| `evaluation/dataset.py` | `Question` model and loader for `data/eval/dev.jsonl` |
| `data/eval/dev.jsonl` | 26 labelled questions (18 EN, 8 DE). Each one lists the provision ids that answer it |
| `docs/adr/0003-…md` | Why local embeddings, why no vector DB, why RRF |

**Result on the real corpus** (`uv run copilot-retrieval compare`):

| Method | Recall@5 EN (n=18) | Recall@5 DE (n=8) | Recall@5 all | MRR@10 |
|---|---|---|---|---|
| bm25 | 0.694 | 0.875 | 0.750 | 0.660 |
| dense | 0.778 | 0.875 | 0.808 | 0.680 |
| hybrid | 0.833 | 1.000 | 0.885 | 0.718 |

The first run takes about 80 seconds, because it downloads the model and embeds about 3,700 chunks (1,742 EN and 1,941 DE).
Later runs take about 10 seconds, because the matrix is cached.

## 2. Concepts (interview depth)

### Why chunk at all, and why 700 characters?
Some provisions are huge (AI Act Annex III, CRA Annex I). One vector for a whole annex
averages everything into mush, and the embedding model only reads the first **128 tokens**
(roughly 500 to 700 characters). So we split on paragraph boundaries and pack paragraphs
until about 700 characters. We never cut mid-sentence unless a single paragraph is too long.
Every chunk also carries its **heading**, so a chunk saying "shall be prohibited" still knows
it belongs to *Article 5, Prohibited AI practices*. This trick is called contextual chunk headers.
*Trade-off:* smaller chunks are more precise but lose context, and larger chunks do the opposite.
Chunk size is a hyper-parameter you **tune with the eval set**, not by gut feeling.

### We evaluate provisions, not chunks
Users get citations like "Article 5", not "chunk 3 of Article 5". So `top_provisions` removes
duplicate chunks of the same provision before computing metrics. This is a small detail that
interviewers like, because it shows you measure what the user actually sees.

### BM25 (sparse, lexical)
BM25 scores a document higher when it contains the query's words, especially **rare** words
(IDF), with diminishing returns for repeats (k1 = 1.5) and a penalty for long documents (b = 0.75).
Strengths: exact terms, article numbers, legal jargon, fully explainable. Weakness: no synonyms.
"Chatbot" doesn't match "interacting directly with natural persons".
**Stemming** helps German a lot: `Systeme`, `Systemen` and `Systems` reduce to one stem.

### Dense retrieval (semantic)
A sentence-embedding model maps text to a 384-dimensional vector. Similar meaning means a
similar direction, which we measure with **cosine similarity** (vectors are normalised, so it is
just a dot product). The model is **multilingual**, so "high-risk AI systems" and
"Hochrisiko-KI-Systeme" score 0.64, while an unrelated word scores below 0.
*Why fastembed:* it runs the model with ONNX Runtime, with no PyTorch and no GPU, so it is small and fast on a laptop.

### Why no vector database?
About 1,900 chunks × 384 floats is about 3 MB per language. One matrix multiply searches all of it in under a
millisecond. A vector DB (FAISS, Qdrant, pgvector) adds approximate search (HNSW), filtering
and updates, which you need at millions of vectors. *Interview line:* "I chose the simplest thing
that meets the latency target, and I know the point at which I'd switch."

### Hybrid search with Reciprocal Rank Fusion
BM25 scores (0 to 30) and cosine scores (−1 to 1) are on different scales, so you can't add them.
RRF ignores scores and uses **ranks**: `score(d) = Σ 1 / (k + rank_i(d))` with k = 60.
A document ranked well by **both** methods rises to the top. It has no weights to tune, which makes it robust.
Our numbers show the classic result: each method misses different questions, and fusion beats both.

### Metrics
- **Recall@5:** of the provisions that answer the question, the share that appears in the top 5.
  This matters most for RAG, because the LLM can only cite what we retrieve.
- **MRR (Mean Reciprocal Rank):** 1 / rank of the first correct hit, averaged. It rewards putting
  the right answer **first**.
- **n matters:** with 8 German questions, one question moves the score by 0.125. Always report n.

### Error analysis (what the misses tell us)
Running the misses per method shows one pattern: **recitals crowd out the article**.
For "Under which conditions is an AI system high-risk?", the top 5 are recitals 52, 48 and 65,
which *discuss* high-risk classification, while Article 6, which *defines* it, is missing. That
is why Step 3 has options such as a re-ranker, a small boost for articles, or showing recitals
only alongside their article. Because we have an eval set, we can now **test** those ideas
instead of guessing.

### Caching and fingerprints
The embedding matrix is saved as `data/index/<hash>.npy`. The hash is SHA-256 over the model
name and every chunk text. If either changes, the hash changes and the matrix is rebuilt,
so the cache can never be stale. This is the same idea as Docker layer caching or the uv lockfile.

### Protocols and test doubles
`Retriever` and `Embedder` are `typing.Protocol`s (duck typing that mypy checks). The CLI and
the hybrid retriever depend on the protocol, not on fastembed. So the unit tests plug in a
`HashingEmbedder`, which is deterministic, instant, and needs no download, and CI stays fast and offline.
Swapping in Gemini or e5 embeddings later means writing one class.

## 3. Likely interview questions

1. *Why hybrid instead of just embeddings?* Legal text is full of exact terms and numbers that
   BM25 nails, while dense retrieval handles paraphrase and cross-language queries. In our measurement
   hybrid recall was 0.885, against 0.750 for BM25 and 0.808 for dense.
2. *How did you choose the chunk size?* By the model's 128-token limit, then validated on the dev set.
   Next I'd sweep 400, 700 and 1,000 and pick by Recall@5.
3. *What is RRF and why k = 60?* Rank-based fusion. k dampens the advantage of the very top ranks.
   60 comes from the original paper (Cormack et al., 2009) and is robust without tuning.
4. *How do you know your eval set isn't biased toward one method?* I wrote the questions in user
   language before running any retriever, and I verified the labels against article titles. It is
   still small and written by me, so Step 3 adds a held-out test set and more paraphrased questions.
5. *How would this scale to 10 million chunks?* An ANN index (HNSW in Qdrant or pgvector), metadata
   filters by regulation, embeddings computed in batch jobs, and BM25 in OpenSearch or Elasticsearch.
6. *Cosine vs dot product vs Euclidean?* On normalised vectors, cosine and dot product are identical,
   and Euclidean gives the same ranking.
7. *How do you make retrieval work across languages?* A multilingual embedding model, plus per-language
   BM25 with the right stemmer. IDs are identical in EN and DE, so labels transfer.
8. *What would you try next to improve recall?* A cross-encoder re-ranker on the top 20, query
   rewriting, an article boost, and a stronger embedding model (e5). Each one gets measured with the same command.

## 4. Do it yourself: commands

**First**, finish the Dependabot PRs (#3, #4, #6, #7, #8): squash-merge them one by one, waiting for CI
after each. Then:
```powershell
cd "D:\AI projects\eu-compliance-copilot"
git switch main
git pull
```
Tell me when that's done, and I'll copy the Step 2 files into your working tree, with `pyproject.toml`
and `uv.lock` regenerated on top of the Dependabot updates.

### 4.1 Issue + branch
On GitHub, create the issue **"Hybrid retrieval with Recall@5 comparison"** in milestone **M1**,
and note its number (e.g. **#11**).
```powershell
git status                      # shows the new/changed files
git switch -c feat/retrieval
```

### 4.2 Run it locally
```powershell
uv sync                                    # installs rank-bm25, numpy, snowballstemmer, fastembed
uv run copilot-ingest all                  # only if data\processed is missing
uv run copilot-retrieval compare           # first run ~1-2 min (model download + embedding)
uv run copilot-retrieval search "Welche KI-Praktiken sind verboten?" --lang de
uv run ruff check . ; uv run mypy ; uv run pytest
```
Expect the table above and **53 passed** (8 of them are the real-corpus tests from Step 1).
Try your own questions with `search`, and try `--method bm25` versus `--method dense` on the same question.

### 4.3 Commits
```powershell
git add pyproject.toml uv.lock .gitignore
git commit -m "build: add rank-bm25, numpy, snowballstemmer and fastembed"

git add src/compliance_copilot/retrieval
git commit -m "feat(retrieval): chunking, BM25, dense and RRF hybrid retrievers"

git add src/compliance_copilot/evaluation data/eval
git commit -m "feat(eval): dev question set and recall/MRR metrics"

git add tests
git commit -m "test(retrieval): unit tests with a hashing embedder"

git add README.md docs
git commit -m "docs: step 2 guide, ADR 0003 and retrieval results"

git status                                 # clean (data/index is ignored)
git push -u origin feat/retrieval
```

### 4.4 PR → green CI → squash merge
Title: `feat: hybrid retrieval with Recall@5 comparison`. Body: paste the results table and add
`Closes #11`. No CI change is needed this time, because the tests use the hashing embedder.
After CI is green, **Squash and merge**, then:
```powershell
git switch main
git pull
git branch -d feat/retrieval
git tag -a v0.0.3 -m "Step 2: hybrid retrieval"
git push origin v0.0.3
```

## 5. Done when
- [ ] `uv run copilot-retrieval compare` prints the BM25 / dense / hybrid table on your laptop
- [ ] CI is green with **53 passed**
- [ ] PR squash-merged, issue closed, tag `v0.0.3` pushed

Send me the PR link for review. **Next:** Step 3, the evaluation harness (a held-out test set,
answerable vs unanswerable questions, and a CI gate that fails when recall drops).
