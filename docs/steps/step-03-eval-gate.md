# Step 3: Golden set + eval gate

**Goal:** turn "retrieval seems good" into a number that CI defends. Any PR that makes
retrieval worse must fail automatically.

**Time:** about 12 hours. **Branch:** `feat/eval-gate`. **Milestone:** M1 – Evaluated retrieval (this closes M1).

**Done when:** a PR that breaks retrieval turns CI red.

---

## 1. What we built

```
data/eval/golden.jsonl  (80 held-out questions)
        │
        ▼
copilot-eval gate ──► hybrid retriever ──► Recall@5 per language + MRR
        │                                        │
        └──── data/eval/baseline.json ◄── compare (allowed drop per metric)
                                                 │
                                   pass ✅ / fail ❌ (exit 1) + job summary in GitHub
```

| File | What it does |
|------|--------------|
| `data/eval/golden.jsonl` | 80 questions: 60 EN, 20 DE, 10 unanswerable. Labels are provision ids, checked against the text |
| `data/eval/baseline.json` | The metrics CI must not fall below, plus the allowed drop per metric |
| `evaluation/harness.py` | Runs questions through retrievers. Computes recall per language and MRR, and collects the **misses** |
| `evaluation/gate.py` | `Baseline` model, `compare()` → one `Check` per metric, markdown table |
| `evaluation/cli.py` | `copilot-eval report`, `gate` and `baseline` |
| `retrieval/hybrid.py` | New: **kind weights**, so recital scores × 0.5 after fusion |
| `retrieval/pipeline.py` | Builds all four methods (`bm25`, `dense`, `rrf`, `hybrid`) for both CLIs |
| `.github/workflows/ci.yml` | New parallel job **`eval-gate`** with model and index caching |
| `tests/evaluation/test_datasets.py` | Guards the question files: 80/60/20/10 shape, id format, no dev/golden overlap |
| `docs/adr/0004-…md` | Why a held-out set, a committed baseline and tolerances |

**Results on the golden set** (`uv run copilot-eval report`):

| Method | Recall@5 EN (n=52) | Recall@5 DE (n=18) | Recall@5 all | MRR@10 |
|---|---|---|---|---|
| bm25 | 0.808 | 0.806 | 0.807 | 0.624 |
| dense | 0.721 | 0.639 | 0.700 | 0.480 |
| rrf (Step 2) | 0.865 | 0.722 | 0.829 | 0.646 |
| **hybrid (Step 3)** | **0.923** | **0.806** | **0.893** | **0.773** |

## 2. Concepts (interview depth)

### Dev set vs held-out test set
This is the same idea as train/validation/test in ML. If you tune on the set you report,
your number is optimistic, because you've overfitted your design choices to it. So:
- **dev (26 Qs):** look at misses, try ideas, pick parameters.
- **golden (80 Qs):** run each decision on it **once**, to confirm it.

We tried recital weights 1.0, 0.85, 0.7, 0.5 and 0.3 on **dev**, then chose 0.5 and ran it on golden once.
Dev went from 0.885 to 0.962, and golden went from 0.829 to 0.893. The gain held on unseen questions, so it's real.

### A small dev set can mislead you (our own finding)
On dev, dense beat BM25 (0.808 vs 0.750). On the larger golden set, **BM25 beats dense**
(0.807 vs 0.700), especially in German (0.806 vs 0.639). With 26 questions, one question is worth
about 0.04. *Interview line:* "My first small eval pointed the wrong way, and the bigger held-out set
corrected it. That's why I report n and treat small differences as noise."
It also explains why hybrid matters: neither method is reliably better on its own.

### Error analysis drives the fix
Step 2's misses showed **recitals crowding out articles**. Recitals explain *why* a rule exists.
Articles say *what* the rule is. Users ask "what", and we cite articles. A 0.5 multiplier after
RRF keeps recitals findable, but ranks them behind an equally good article. We did it this way because:
- **Dropping recitals** scored the same on dev, but would lose them for "why" questions and for Step 4's context.
- A **cross-encoder re-ranker** is heavier (a second model and more latency). It's an option for later,
  and would be measured with the same gate.

### What the gate compares, and why tolerances
`baseline.json` is the **contract**. CI recomputes the metrics and fails if any metric drops below
`baseline − tolerance`:
- `recall_all` and `mrr`: 0.02, which is about one question out of 70. Losing one question can be noise, but losing two is a regression.
- `recall_en`: 0.04. `recall_de`: 0.06, because a single German question is worth 0.056.
Without a tolerance, tiny float differences between machines could make CI **flaky**, and a flaky
gate gets ignored or switched off. Your laptop and my container produced identical numbers, which is a good sign.

### Ratcheting the baseline
When a PR improves retrieval, the author runs `copilot-eval baseline` and commits the new file **in the
same PR**. Reviewers see the metric change in the diff. The bar only moves up, and only on purpose.
This is the same pattern as coverage ratchets or performance budgets.

### Why a separate CI job
- It runs **in parallel** with `quality-checks`, so the total time is the same.
- It's its own **required status check**, so it's clear what failed: code quality or model quality.
- **Caching:** the model (about 220 MB) is cached under a fixed key. The embedding index is cached under a key
  that hashes the manifest and the retrieval code. If they change, the key misses and the index is rebuilt.
  The index file name is also a hash of the content, so a stale index can never be used.
- **Job summary:** the gate writes its table and the list of failing questions to `$GITHUB_STEP_SUMMARY`,
  so reviewers see *what* broke without reading logs.

### Unanswerable questions
Ten questions (GDPR fines, NIS2 deadlines, German minimum wage…) are outside the corpus. Retrieval
always returns *something*, so recall makes no sense for them. They're kept for Step 4, where the
copilot must say "not covered by the AI Act or CRA" instead of making something up.
Some are deliberate **hard negatives**: NIS2 and DSA sound close to the CRA and AI Act.

### Testing the tests
`test_datasets.py` checks the question files themselves: exact counts, the id format, that
answerable ⇔ has labels, and that dev and golden don't overlap. Data is code: if someone breaks a
label file, CI should say so.

## 3. Likely interview questions

1. *How do you evaluate a RAG system?* Separate retrieval from generation. For retrieval, use Recall@k and MRR on
   labelled questions. For generation, use faithfulness and citation accuracy (Step 6). Use a held-out set, report n, and gate it in CI.
2. *How did you build the golden set?* I wrote questions in user language before looking at results,
   labelled them with provision ids, checked each label against the text, and added unanswerable and hard-negative questions.
3. *Isn't 80 questions too few?* It's enough to catch real regressions (two or more questions) and cheap to run on
   every PR. It's not enough for fine-grained claims, which is why I report n and use tolerances. Next would be
   more questions, possibly LLM-generated with human review.
4. *How do you stop the gate from being flaky?* Deterministic local embeddings, a pinned lockfile, tolerances
   sized to one question, and fixed model names in cache keys.
5. *What happens when you improve the system?* Update the baseline in the same PR, so it's reviewed like code.
6. *Why did BM25 beat dense embeddings?* Legal text is full of exact terms. The small multilingual model
   truncates at 128 tokens and wasn't trained on legal German. Hybrid gets the best of both.
7. *Why not tune on the golden set?* That would be overfitting your choices. The number would stop
   predicting real-world quality.
8. *What would you add in production?* Tracking metrics over time (a dashboard), questions sampled from real user logs,
   a per-regulation breakdown, and alerting if production retrieval drifts.

## 4. Do it yourself: commands

I'll copy the files into `D:\AI projects\eu-compliance-copilot`, except `ci.yml`, which you paste yourself.

### 4.1 Issue + branch
On GitHub, create the issue **"Golden set and CI eval gate"** in milestone **M1**, and note its number (e.g. **#13**).
```powershell
cd "D:\AI projects\eu-compliance-copilot"
git switch main
git pull
git status                      # the copied Step 3 files show up here
git switch -c feat/eval-gate
```

### 4.2 Update the CI workflow (by hand, as before)
Paste the PowerShell block from the chat. It rewrites `.github\workflows\ci.yml` with the new
`eval-gate` job. Check it with `git diff .github/workflows/ci.yml`. Only lines are added at the end.

### 4.3 Run it locally
```powershell
uv sync
uv run copilot-eval report      # table above + the 8 questions hybrid still misses
uv run copilot-eval gate        # prints the check table and "passed"
uv run ruff check . ; uv run mypy ; uv run pytest
```
Expect **71 passed**. Read the misses: they are Step 4+ material. For example, "complain to an authority"
finds the market surveillance articles but not Article 85.

### 4.4 Commits
```powershell
git add src/compliance_copilot/retrieval
git commit -m "feat(retrieval): down-weight recitals after RRF fusion"

git add src/compliance_copilot/evaluation pyproject.toml uv.lock
git commit -m "feat(eval): golden-set harness, baseline and gate command"

git add data/eval
git commit -m "feat(eval): 80-question golden set and committed baseline"

git add tests
git commit -m "test(eval): harness, gate, CLI and dataset checks"

git add .github/workflows/ci.yml
git commit -m "ci: add eval-gate job with model and index caching"

git add README.md docs
git commit -m "docs: step 3 guide, ADR 0004 and golden-set results"

git push -u origin feat/eval-gate
```

### 4.5 PR → both checks green → squash merge
Title: `feat: golden set and CI eval gate`. Body: the results table, plus `Closes #13`.
Wait for **both** `quality-checks` and `eval-gate`. Open the `eval-gate` run and look at its
**Summary** page, where the gate table appears. The first run is slower (model download), and later runs use the cache.
Then **Squash and merge**:
```powershell
git switch main
git pull
git branch -d feat/eval-gate
```

### 4.6 Make the gate required
GitHub → **Settings → Rules → Rulesets → protect-main → Require status checks to pass → Add checks**,
then type `eval-gate` and select it. Save. Now nobody, including you, can merge a PR that lowers retrieval quality.

### 4.7 Prove it: a PR that breaks retrieval
```powershell
git switch -c test/break-retrieval
```
In `src\compliance_copilot\retrieval\hybrid.py`, change `"rct": 0.5` to `"rct": 1.0`. Then:
```powershell
git commit -am "test: deliberately remove the recital weight"
git push -u origin test/break-retrieval
```
Open a PR titled **"DO NOT MERGE: eval gate demo"**. Expected result: `quality-checks` ✅, `eval-gate` ❌,
with recall_all 0.893 → 0.829, and the **Merge** button blocked. Take a screenshot of the summary,
which is great for your README or LinkedIn. Then **close the PR without merging** and clean up:
```powershell
git switch main
git branch -D test/break-retrieval
git push origin --delete test/break-retrieval
```

### 4.8 Tag and close the milestone
```powershell
git tag -a v0.0.4 -m "Step 3: golden set and eval gate"
git push origin v0.0.4
```
GitHub → **Issues → Milestones → M1 → Close milestone**. M1 is done.

## 5. Done when
- [ ] `eval-gate` is green on the PR, and its summary shows the check table
- [ ] `eval-gate` is a required check in `protect-main`
- [ ] The demo PR shows `eval-gate` ❌ and merge blocked, and it's closed without merging
- [ ] Tag `v0.0.4` is pushed and milestone M1 is closed

Send me the demo PR link (the red one) for review. **Next:** Step 4, the answer layer:
grounded answers with checked citations and refusals, rate limits, Docker, and the first keyless deploy to Azure (`v0.1.0`).
