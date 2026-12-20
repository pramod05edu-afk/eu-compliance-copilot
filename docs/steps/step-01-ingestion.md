# Step 1: Ingestion (AI Act + CRA, German + English)

**Goal:** turn the two regulations into clean, citable units (articles, recitals and annexes)
in both languages, with a manifest that proves exactly which data we used.

**Time:** about 10 hours. **Branch:** `feat/ingestion`. **Milestone:** M1 – Evaluated retrieval.

**Done when:** every article exists in both languages with the same ID, and a test checks the counts.

---

## 1. What we built

```
copilot-ingest download   → data/raw/{ai_act,cra}_{en,de}.xhtml   (official XHTML from the EU)
copilot-ingest parse      → data/processed/*.jsonl                  (one provision per line)
copilot-ingest manifest   → data/manifest.json                      (source URL + SHA-256 + counts)
copilot-ingest verify     → fails if any hash differs, or an ID is missing in one language
copilot-ingest all        = download + parse + manifest
```

| File | What it does |
|------|--------------|
| `ingest/sources.py` | The corpus definition: two CELEX numbers (`32024R1689` AI Act, `32024R2847` CRA) and two languages |
| `ingest/download.py` | Asks the EU **Cellar API** for each document with content negotiation, then downloads the exact version. Retries with exponential backoff |
| `ingest/parse.py` | Splits the Official Journal XHTML by its stable ids `art_5`, `rct_12`, `anx_III`; cleans whitespace; joins "(a)" labels to their text; records chapter/section |
| `ingest/models.py` | `Provision` (Pydantic): `id`, `regulation`, `lang`, `kind`, `number`, `title`, `chapter`, `section`, `text` |
| `ingest/manifest.py` | SHA-256 hashing, manifest read/write, verification |
| `ingest/cli.py` | The `copilot-ingest` command (registered in `pyproject.toml` under `[project.scripts]`) |
| `tests/fixtures/mini_act.xhtml` | A tiny hand-written document with the same structure, so unit tests run offline in milliseconds |
| `tests/ingest/test_corpus.py` | Checks the **real** corpus: counts, EN/DE parity, no empty provisions. Skipped if the data isn't downloaded |
| `data/manifest.json` | Committed to git. Raw and processed files are git-ignored |

**Result on the real corpus:**

| Regulation | Articles | Recitals | Annexes | IDs identical EN/DE |
|------------|----------|----------|---------|---------------------|
| AI Act (2024/1689) | 113 | 180 | 13 | ✅ |
| Cyber Resilience Act (2024/2847) | 71 | 130 | 8 | ✅ |

We added **annexes** to the plan's "articles and recitals", because AI Act Annex III
(the list of high-risk systems) is one of the most-asked parts of the law.

## 2. Concepts (interview depth)

### Why not just scrape EUR-Lex?
EUR-Lex pages sit behind a bot-protection challenge (AWS WAF). Getting around it would
break the site's rules and be fragile. The EU publishes the same documents for machines
through the **Publications Office Cellar API**:
`GET https://publications.europa.eu/resource/celex/32024R1689` with
`Accept: application/xhtml+xml` and `Accept-Language: deu` returns a **303 redirect** to the
exact document version. This is **HTTP content negotiation**: one URL, and the headers choose the format and language.
*Interview line:* "I used the official API instead of scraping. It's more stable, it's allowed,
and the redirect gives me a version-pinned URL for lineage."

### Stable IDs make the whole system work
The Official Journal marks every unit with ids like `art_5`. We build our own id
`ai_act:art:5`, which is **the same in German and English**. That gives us:
- **Citations**: the LLM must answer with these ids, and we can check them (Step 4).
- **Cross-lingual evaluation**: a German question about Article 5 is graded against the same label as the English one (Step 3).
- **Chunking by structure**: legal text has natural boundaries. Splitting by article beats fixed-size chunks for citability. (Long articles get sub-chunked in Step 2.)

### Data lineage and reproducibility
- Raw data is **not in git**: it's 4 MB of generated files that can be re-created. The **manifest is in git**.
- The manifest stores the **source URL, SHA-256 hash, size and counts** for every file. It has no timestamps, so it only changes when the data changes, and a diff is meaningful.
- `verify` re-hashes everything. If the EU publishes a corrigendum, CI goes red, and updating the data becomes a reviewed PR (`chore(data): update CRA to corrigendum …`). That is **data versioning**, the same idea as DVC or LakeFS, kept small.
- **SHA-256** is a cryptographic hash: any change to the file gives a completely different digest, and finding two files with the same hash is practically impossible.

### Determinism
The same input gives byte-identical output on Windows and Linux. We sort provisions, write UTF-8 with LF
line endings, and use stable JSON. Without that, hashes would differ between your laptop and CI.

### Testing strategy: the test pyramid
- **Unit tests** on a tiny fixture: fast, offline, test one behaviour each (label joining, chapter detection, recital number removal).
- **Mocked HTTP** with `httpx.MockTransport`: we test redirects, retries and errors without touching the network.
- **Data tests** on the real corpus, run in CI after download. They check the counts that the "done when" asks for.

### Retries with exponential backoff
Network calls fail. We retry connection errors and 5xx responses (wait 1 s, then 2 s), but **not 4xx**,
because a 404 won't fix itself. In production you would add jitter so many clients don't retry in sync.

## 3. Likely interview questions

1. *How did you get the data, and why that way?* (Cellar API, content negotiation, no scraping.)
2. *How do you chunk legal documents?* By structural units with stable IDs. Then sub-chunk long articles with overlap, keeping the parent ID for citation.
3. *How do you know your data hasn't changed between runs?* Manifest plus SHA-256 verified in CI.
4. *Why is raw data not in git?* Size and churn. Git is for source, the manifest is the contract, and data can be re-created.
5. *How do you test code that calls an external API?* Mock the transport for unit tests, and keep a small number of real integration checks in CI.
6. *What would you change at scale?* Object storage (S3/Blob) for raw data, DVC or Delta tables for versioning, a scheduled ingestion job, and alerts when the counts change.
7. *Why Pydantic for the data model?* Validation at the boundaries, typed fields, and free JSON serialisation.

## 4. Do it yourself: commands

The files are already in `D:\AI projects\eu-compliance-copilot` (copied onto your `main`
working tree as uncommitted changes). Leave the 5 Dependabot PRs alone until this PR is merged.
Dependabot rebases them automatically afterwards.

### 4.1 Issue + branch
On GitHub, create the issue **"Ingest AI Act and CRA (DE+EN) with data manifest"** in milestone **M1**, and note its number (e.g. **#6**). Then:
```powershell
cd "D:\AI projects\eu-compliance-copilot"
git status                      # shows the new/changed files
git switch -c feat/ingestion    # uncommitted changes come with you
```

### 4.2 Update the CI workflow (by hand, as before)
Paste the PowerShell block from the chat. It replaces `.github\workflows\ci.yml` with a version that
downloads, parses and verifies the corpus before running the tests.

### 4.3 Run it locally
```powershell
uv sync                               # installs httpx, lxml, lxml-stubs
uv run copilot-ingest download
uv run copilot-ingest parse
uv run copilot-ingest verify          # must print OK: your data == the committed manifest
uv run ruff check . ; uv run mypy ; uv run pytest
```
Expect **29 passed** (8 of them are the real-corpus tests). Open
`data\processed\ai_act_en.jsonl` in VS Code and find `"ai_act:art:5"` to see a real provision.

### 4.4 Commits
```powershell
git add pyproject.toml uv.lock
git commit -m "build: add httpx and lxml for ingestion"

git add src/compliance_copilot/ingest
git commit -m "feat(ingest): download, parse and manifest for AI Act and CRA"

git add tests
git commit -m "test(ingest): offline fixture, mocked HTTP and real-corpus checks"

git add data/manifest.json
git commit -m "chore(data): pin corpus with SHA-256 manifest"

git add .github/workflows/ci.yml
git commit -m "ci: ingest and verify corpus before tests"

git add README.md docs
git commit -m "docs: step 1 guide and ADR 0002 on data sourcing"

git status                            # clean (data/raw and data/processed are ignored)
git push -u origin feat/ingestion
```

### 4.5 PR → green CI → squash merge
Title: `feat: ingest AI Act and CRA (DE+EN) with data manifest`, with `Closes #6` in the body.
Check that the **"Verify corpus"** step in the CI log prints `OK`. Then **Squash and merge** and run:
```powershell
git switch main
git pull
git branch -d feat/ingestion
```
Then merge the Dependabot PRs one by one, waiting for CI after each.

## 5. Done when
- [ ] CI log shows `OK: all hashes match the manifest and every provision exists in every language`
- [ ] CI shows **29 passed**, including `test_provision_counts` and `test_every_provision_exists_in_both_languages`
- [ ] PR squash-merged and the issue closed

Send me the PR link for review. **Next:** Step 2, retrieval (BM25 baseline, then dense, then hybrid).
