# Step 4b: Docker image + GitHub Container Registry

**Goal:** one immutable, tested image that runs the copilot the same way on your laptop, in CI,
and in the cloud.

**Time:** about 4 hours. **Branch:** `feat/docker`. **Milestone:** M2 – Deployed copilot.

**Done when:** CI builds and smoke-tests the image on the PR, and after the merge the image is in GHCR
and `docker run` answers a question with a correct citation.

---

## 1. What we built

```
Dockerfile
 ├─ stage 1 "builder"   python:3.12-slim + uv
 │    1. uv sync --locked --no-dev        (dependency layer, cached until uv.lock changes)
 │    2. copy src/, install the package   (code layer)
 │    3. copilot-ingest download/parse/verify  → data/processed  (fails if the EU text changed)
 │    4. build retrievers once           → models/ (embedding model) + data/index/ (vectors)
 └─ stage 2 "runtime"   python:3.12-slim, non-root user 10001
      .venv + data/processed + data/index + models      HF_HUB_OFFLINE=1, WARMUP=true
      HEALTHCHECK → /health        CMD uvicorn … --proxy-headers

.github/workflows/docker.yml  (job "docker-build")
  every PR:      build → smoke test with --network none
  main / v* tag: … → log in to ghcr.io → push  :sha-abc1234  :main  (:0.1.0 :0.1 on tags)
```

| File | What it does |
|------|--------------|
| `Dockerfile` | Multi-stage build described above |
| `.dockerignore` | Keeps `.env`, `.git`, `.venv`, tests and data caches out of the build context |
| `.github/workflows/docker.yml` | Build, smoke test, push to GHCR |
| `.github/dependabot.yml` | Adds weekly base-image updates (`docker` ecosystem) |
| `api/main.py` | New `GET /ready`. Warmup loads indexes **without** needing the LLM key |
| `docs/adr/0006-container-image.md` | Why we bake data in, and the image facts |

**Measured on my build:** about 1.05 GB image, **healthy in about 10 s**, about **650 MB RAM**. It works with
`--network none`, runs as uid 10001, and returns `/ask` → 503 without a key.

## 2. Concepts (interview depth)

### Image vs container vs registry
An **image** is a read-only, layered filesystem plus metadata (env, user, command). A **container** is a
running instance of it. A **registry** (GHCR, Docker Hub, Azure Container Registry) stores images by
`name:tag`, and each one also has a content digest (`sha256:…`).

### Layers and cache order
Each instruction creates a layer. When an instruction's inputs change, that layer and all later
ones are rebuilt. So the slow, rarely changing things go first (dependencies from `uv.lock`), and code goes last.
A typical code change rebuilds in seconds. *Interview line:* "I copy the lockfile before the source,
so dependency layers are cached across commits."

### Multi-stage builds
The builder has uv, caches and raw downloads. The runtime stage copies only the results. That gives a smaller
image and a smaller **attack surface**: no build tools or raw data in production.

### Bake the data in, or download at startup?
We **bake in** the corpus, model and index. Startup is fast (about 10 s, which matters for scale-to-zero), there's
no runtime dependency on Hugging Face or EUR-Lex, and every replica is identical. The trade-off is a bigger image,
and a data change needs a new image, which is actually what we want: data is versioned like code.
At larger scale you'd put data in object storage and mount it, or use a vector DB.

### Reproducibility chain
`uv.lock` pins every package. The manifest pins every source document by SHA-256, and the build
**verifies** it. The image tag `sha-abc1234` pins the exact commit. So you can name precisely what's running.

### Security defaults
A non-root user, no secrets in the image (the key comes at runtime from the platform), and `.dockerignore`
stopping `.env` from ever entering the build context. Base-image updates arrive via Dependabot.
Next level (not now): image scanning (Trivy), signing (cosign), a read-only root filesystem.

### Liveness vs readiness
**Liveness** (`/health`) answers "is the process alive?", and if it fails the platform restarts the container.
**Readiness** (`/ready`) answers "can it serve traffic?", here meaning the indexes are loaded. Don't make liveness depend on slow or
external things like the LLM, or one outage restarts your containers in a loop.

### Smoke test with the network off
CI runs the image with `--network none` and checks `/ready`, `/health`, the 503 on `/ask` without a key,
and the non-root user. This **proves** the image is self-contained, rather than just hoping so.

### Tags: immutable vs moving
`sha-abc1234` never changes, so deploy *that*. `main` moves with every merge, which is convenient for "latest".
`0.1.0` and `0.1` come from git tags (semver). Deploying by immutable tag makes rollbacks trivial: just redeploy the old tag.

### GHCR and `GITHUB_TOKEN`
The workflow gets a short-lived `GITHUB_TOKEN` and asks for `packages: write` only. There's no personal token
to store or leak. Pull requests build but **don't push**, because only `main` and tags publish.

## 3. Likely interview questions

1. *How do you make Docker builds fast?* Order layers by change frequency, use a lockfile-first copy, cache mounts
   for the package manager, and a CI layer cache (`type=gha`).
2. *Why multi-stage?* Smaller and safer runtime images. Build tools and caches stay behind.
3. *Why bake the model into the image?* Fast cold starts, no runtime download dependency, identical replicas.
   The cost is image size.
4. *What's the difference between liveness and readiness probes?* See above. Never let an external dependency fail liveness.
5. *How do you handle secrets in containers?* Never at build time, never in the image. Inject at runtime from a secret store
   (Container Apps secrets, Key Vault). `.dockerignore` excludes `.env`.
6. *Which image tag do you deploy?* The immutable `sha-…` (or semver) tag, not a moving one.
7. *How do you know the image works before it ships?* An automated smoke test in CI on the exact image, with the network off.
8. *Why is the image 1 GB and is that a problem?* Mostly ONNX Runtime and the 220 MB model. It's fine for this platform. To shrink it:
   a quantized model, a remote embedding API, or a distroless base.

## 4. Do it yourself: commands

### 4.1 Issue + branch (branch first!)
GitHub: create the issue **"Docker image and GHCR publishing"** in **M2**, and note its number (e.g. **#20**).
```powershell
cd "D:\AI projects\eu-compliance-copilot"
git switch main
git pull
git switch -c feat/docker
git status        # Dockerfile, .dockerignore, api/main.py, tests, docs
```

### 4.2 Add the two GitHub files (paste block from the chat)
It writes `.github\workflows\docker.yml` and `.github\dependabot.yml`. Check with `git status`.

### 4.3 Checks
```powershell
uv run ruff check . ; uv run mypy ; uv run pytest      # expect 120 passed
```

### 4.4 Optional: run Docker locally
This needs **Docker Desktop** (free for personal and education use, and it uses WSL 2). If you don't have it, skip this step,
because CI builds and tests the image for you.
```powershell
docker build -t compliance-copilot .
docker run --rm -p 8000:8000 --env-file .env compliance-copilot
```
Open http://127.0.0.1:8000 and ask "Which AI practices are prohibited?".

### 4.5 Commits
```powershell
git add src/compliance_copilot/api/main.py tests
git commit -m "feat(api): readiness probe; warm up indexes without the LLM key"

git add Dockerfile .dockerignore
git commit -m "build: multi-stage Docker image with verified corpus and baked model"

git add .github/workflows/docker.yml .github/dependabot.yml
git commit -m "ci: build, smoke-test and publish the image to GHCR"

git add README.md docs
git commit -m "docs: step 4b guide and ADR 0006"

git push -u origin feat/docker
```

### 4.6 PR → three checks green → squash merge
Title: `feat: Docker image and GHCR publishing`. **Fill in the template this time:** what it does,
how it was tested (the smoke-test step, plus your local run if you did it), and `Closes #20`.
Wait for `quality-checks`, `eval-gate` **and the new `docker-build`**. Open its log and find "ready after Ns".
Then squash and merge:
```powershell
git switch main
git pull
git branch -d feat/docker
```

### 4.7 After the merge
1. **Actions** tab: the Docker workflow on `main` now **pushes** the image. Wait for it to go green.
2. Your GitHub profile → **Packages** → `eu-compliance-copilot` → **Package settings** → **Change visibility → Public**.
   The cloud host can then pull it without credentials, and recruiters can see it.
3. **Settings → Rules → protect-main**: add `docker-build` as a required check.
4. If you have Docker: `docker run --rm -p 8000:8000 --env-file .env ghcr.io/pramod05edu-afk/eu-compliance-copilot:main`

## 5. Done when
- [ ] `docker-build` is green on the PR, and its log shows the smoke test passing
- [ ] The image `ghcr.io/pramod05edu-afk/eu-compliance-copilot:main` exists and is public
- [ ] `docker-build` is a required check

Send me the PR link. **Next:** 4c, keyless deploy (GitHub OIDC) plus a post-deploy smoke test and tag `v0.1.0`.
Azure if your student access works by then, otherwise Hugging Face Spaces.
