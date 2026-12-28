# Step 4c: Continuous deployment to Render (free, no card)

**Goal:** every merge to `main` goes live automatically, and the pipeline proves it worked.

**Time:** about 4 hours. **Branch:** `feat/deploy-render`. **Milestone:** M2 – Deployed copilot.

**Done when:** a public URL answers "Which AI practices are prohibited?" with a citation of
AI Act Art. 5, the `deploy` job's smoke test is green, and `v0.1.0` is tagged.

---

## 1. Why the plan changed (tell this story in interviews)

| Plan | What happened |
|---|---|
| Azure for Students | Microsoft can't verify the SRH email domain |
| Hugging Face Spaces | Docker Spaces now need a paid plan |
| Render free (512 MB, no card) | Our 4b image peaked at **690 MB** → killed (exit 137) |
| Smaller int8 model | Still 541 MB, **and the eval gate failed it** (MRR −0.030) |
| Gemini embedding API | Free tier counts each text as a request: 1,000/day = 4 days for the corpus |
| Mistral embedding API | Free plan no longer includes API access |
| **Jina AI embedding API** | Batch = 1 request; corpus in ~8 min. App needs **85 MB**, image 385 MB (was 1.05 GB) |

*Interview line:* "The free host had 512 MB. I measured where the memory went (575 MB was the ONNX
embedding model), tried quantizing it, and my own eval gate rejected that because MRR dropped.
So I moved embeddings to an API, kept BM25 as a fallback, and added a 512 MB limit to the CI smoke test."

## 2. What we built

```
PR:    quality-checks ─ eval-gate (Jina key from secrets) ─ docker-build (smoke test at 512 MB)
main:  docker-build ─> push ghcr.io/...:main + :sha-abc1234
       deploy ─> POST Render deploy hook with imgURL=<image>@sha256:<digest>
              ─> poll /health until git_sha == this commit
              ─> smoke test: /ready, 422 on a 600-char question, one real question → cites ai_act:art:5
```

| File | What changed |
|------|--------------|
| `retrieval/embeddings.py` | New `ApiEmbedder` base (batching, throttling, retries, normalisation) with `JinaEmbedder` (default) and `GeminiEmbedder` |
| `retrieval/dense.py` | If the embedding call fails, dense returns nothing and hybrid uses **BM25 alone** |
| `config.py` | `EMBEDDING_API_KEY`, default model `jina-embeddings-v3`, `GIT_SHA` |
| `api/main.py` | `/health` and `/ready` report `git_sha` |
| `pyproject.toml` | `fastembed` moved to an optional extra: `uv sync --extra local` |
| `Dockerfile` | No local model. Corpus vectors reused from CI's cache or built with a **build secret** |
| `ci.yml` | eval-gate gets `EMBEDDING_API_KEY`; no model cache any more |
| `docker.yml` | Restores the index cache, passes the secret, 512 MB smoke test, new `deploy` job, manual "Run workflow" |
| `deploy/smoke_test.py` | Post-deploy check (standard library only) |
| `data/eval/baseline.json` | Re-measured with the new embedder (you generate it, section 4) |
| `docs/adr/0007-…` | The decision record behind section 1 |

## 3. Concepts (interview depth)

### Continuous delivery vs continuous deployment
Delivery: every merge *could* go to production with one click. Deployment: it *does*, automatically.
We do continuous deployment, which is only safe because of the gates before it (tests, eval gate,
image smoke test) and the check after it (post-deploy smoke test).

### Build once, deploy the same bytes
CI builds the image once, tests it, and deploys it **by digest** (`@sha256:…`), not by a moving tag
like `:main`. A tag can be repointed. A digest can't, so what runs in production is exactly what passed the tests.

### Verifying a deploy
"The deploy API returned 200" only means Render accepted the request. We bake the commit into the
image (`GIT_SHA` build arg) and wait until `/health` reports it. Then we test real behaviour. This
catches a crash on start, a missing secret, or a bad config.

### Secrets vs variables
- **Secrets** (`EMBEDDING_API_KEY`, `RENDER_DEPLOY_HOOK`): encrypted, masked in logs, and not given to PRs from forks.
- **Variables** (`RENDER_URL`): plain config, visible.
- **Build secrets** (`RUN --mount=type=secret`): available to one `RUN` command, **never stored in a layer**.
  `ENV`/`ARG` with a key would leak into the image history (`docker history`).
- Dependabot PRs get *Dependabot secrets*, not Actions secrets. That's why the key is added in both places.

### Graceful degradation
An external API will fail sometimes. Instead of a 500, dense search returns nothing and hybrid
search uses BM25 alone (golden Recall@5 0.81 instead of 0.89). The answer is a bit worse, but you still get one.

### GitHub Environments
The `deploy` job uses `environment: production`. GitHub shows deployments on the repo page with
the URL, and you can add protection rules later (required reviewer, wait timer).

### Rollback
Revert the PR: the merge deploys the previous code through the same pipeline. Emergency option:
redeploy an older image in Render. *Interview line:* "Rollback is a normal deploy of an older version, so
it's tested the same way."

## 4. Your steps

### 4.1 Get a Jina AI API key (free, no card)
1. Open **jina.ai/api-key** (sign in with Google or GitHub if asked) and copy the key.
   It comes with 10M free tokens; the whole project needs about 1-2M.
2. Put it in your local `.env`: `EMBEDDING_API_KEY=...` (never in chat, never in git).
3. GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**:
   name `EMBEDDING_API_KEY`, value = the key.
4. Same page, **Dependabot** tab → **New repository secret** → the same name and value.

### 4.2 Files and a local check
The files are already in your working tree on `main`. Branch first, then write the two
workflow files with the paste block (`step4c-github-paste.ps1`, pasted into PowerShell in the repo folder):
```powershell
cd "D:\AI projects\eu-compliance-copilot"
git switch -c feat/deploy-render     # your uncommitted changes come along
# paste the block here, then:
git status
```
Then:
```powershell
uv sync                       # removes fastembed/onnxruntime (now an optional extra)
uv run pytest
uv run copilot-eval report    # first run embeds the corpus via Jina: about 8 minutes
```
**Send me the `report` table.** We compare it with the MiniLM numbers before writing the new baseline:
```powershell
uv run copilot-eval baseline  # writes data/eval/baseline.json with the Jina numbers
uv run copilot-eval gate      # should pass against its own baseline
```

### 4.3 Commits (one idea each)
```powershell
git add src/compliance_copilot/retrieval src/compliance_copilot/evaluation src/compliance_copilot/config.py pyproject.toml uv.lock tests/retrieval .env.example
git commit -m "feat(retrieval): API embeddings (Jina AI) with BM25 fallback"
git add src/compliance_copilot/api/main.py tests/test_health.py
git commit -m "feat(api): report the deployed commit in /health"
git add Dockerfile .dockerignore
git commit -m "build: slim image without a local model (385 MB, 85 MB RAM)"
git add .github deploy
git commit -m "ci: deploy to Render with a post-deploy smoke test"
git add data/eval/baseline.json
git commit -m "chore(eval): re-baseline with Jina embeddings"
git add README.md docs
git commit -m "docs: ADR 0007 and step 4c guide"
git status    # clean
git push -u origin feat/deploy-render
```
Open the PR and **fill in the template** (what, why, how tested, the new eval table). Create an
issue first ("Deploy to a free host with a post-deploy smoke test", milestone M2) and put `Closes #N` in the PR.
Check **Files changed** before merging. All three checks must be green.

### 4.4 Merge, then create the Render service
After the merge, the Docker run publishes the slim image as `:main`. The `deploy` job is
**skipped** for now (no `RENDER_URL` yet). That's expected.

1. **render.com → Get started → sign up with GitHub** (no card).
2. **New + → Web Service → Existing image**. Image URL: `ghcr.io/pramod05edu-afk/eu-compliance-copilot:main`.
3. Name `eu-compliance-copilot`, region **Frankfurt**, instance type **Free**.
4. **Environment variables:** `LLM_API_KEY` (Groq) and `EMBEDDING_API_KEY` (Jina).
5. **Advanced → Health Check Path:** `/health`. Then **Deploy**.
6. When it shows **Live**, open the `https://….onrender.com` URL and ask a question.

### 4.5 Connect the pipeline
1. Render service → **Settings → Deploy Hook** → copy the URL (it contains a key: treat it as a secret).
2. GitHub → **Settings → Secrets and variables → Actions**:
   - **Secrets** tab: `RENDER_DEPLOY_HOOK` = the hook URL.
   - **Variables** tab: `RENDER_URL` = `https://….onrender.com` (no trailing slash).
3. **Actions → Docker → Run workflow → main**. Watch the `deploy` job: it waits for the new
   commit and prints `PASS` lines. The repo's front page now shows **Deployments: production**.

### 4.6 Release
In a small docs PR, put the live URL into the README (replace `_RENDER_URL_`) and update the results table.
After it deploys green:
```powershell
git switch main
git pull
git tag -a v0.1.0 -m "v0.1.0: first public deploy"
git push origin v0.1.0
```
Then **Releases → Draft a new release** → tag `v0.1.0` → **Generate release notes** → Publish.
This is the version you put on your CV.

## 5. Interview questions

1. *Why deploy by digest and not by tag?* Tags move; a digest is the content hash. We deploy the exact bytes we tested.
2. *How do you know a deploy worked?* `/health` reports the baked-in commit; we wait for it, then run a functional smoke test.
3. *How do you keep secrets out of the image?* BuildKit secret mounts at build time; platform env vars at runtime; `.dockerignore` keeps `.env` out of the context.
4. *What happens when the embedding API is down?* Dense search returns nothing, hybrid falls back to BM25, and a warning is logged. The answer is slightly worse, but it still works.
5. *Why not keep the local model and buy more RAM?* Budget €0. I measured, tried int8, and the eval gate showed a real quality loss. The API kept quality and cut RAM by 88%.
6. *Trade-offs of the free host?* Sleeps after 15 minutes (about 1 minute cold start), 0.1 CPU, and free limits can change. Fine for a demo; a company would pay for always-on and SLAs.
7. *How would you roll back?* Revert the PR (a normal, tested deploy), or redeploy a previous image digest.
8. *How would you move this to Azure?* Same image and smoke test. Replace the deploy step with GitHub OIDC → Azure login → `az containerapp update --image …@digest`.
