# Step 0: Foundation (repo, tooling, CI, team workflow)

**Goal:** a repository that looks and behaves like a company codebase before any AI code
exists. Every later step plugs into this. If a change breaks lint, types or tests, CI blocks the merge.

**Time:** about 5 hours. **Branch:** `chore/project-foundation`. **Milestone:** M1 – Evaluated retrieval.

---

## 1. What we built, and why

| File | What it does | Why a company does it |
|------|--------------|------------------------|
| `pyproject.toml` | Single source of truth: dependencies, tool config, Python version | One file instead of `requirements.txt` + `setup.py` + `.flake8` + … |
| `uv.lock` | Exact versions + hashes of every dependency | Reproducible installs. CI installs the same thing as your laptop |
| `.python-version` | Pins Python 3.12 | Everyone runs the same interpreter |
| `src/compliance_copilot/` | Application code in a **src layout** | Tests import the *installed* package, which catches packaging bugs early |
| `config.py` | Typed settings from env vars (pydantic-settings) | **12-factor app**: config lives in the environment, never in code |
| `api/main.py` | FastAPI app with `/health` | Hosting platforms (Azure Container Apps, Kubernetes) and load balancers need a health/liveness endpoint |
| `tests/test_health.py` | First tests | CI needs something to run; coverage floor is set to 80 % |
| `.pre-commit-config.yaml` | Runs checks on every `git commit` | Catches problems in seconds, before CI or a reviewer sees them |
| `.github/workflows/ci.yml` | Lint → format → types → tests on every PR | The **quality gate**: nothing reaches `main` unless it is green |
| `.github/pull_request_template.md` | PR checklist | Consistent, reviewable PRs |
| `.github/ISSUE_TEMPLATE/*` | Feature and bug templates | Work is tracked as issues with acceptance criteria |
| `.github/dependabot.yml` | Weekly dependency-update PRs | Supply-chain hygiene and security patches |
| `CONTRIBUTING.md` | Team rules | Shows you understand team process |
| `docs/adr/0001-…` | Architecture Decision Record | Writes down *why* a decision was made, which interviewers love |
| `.gitignore`, `.env.example` | Keep secrets, caches and data out of git | Leaked API keys are a classic incident |

## 2. Concepts to understand (interview depth)

### Git and GitHub Flow
- **Commit** = snapshot plus message. **Branch** = movable pointer to a commit. **Remote** (`origin`) = the GitHub copy.
- **GitHub Flow:** `main` is always deployable. Every change happens on a short-lived branch, goes through a PR, and is merged after CI passes.
- **GitFlow** (develop/release/hotfix branches) suits scheduled releases. It's overkill for continuously deployed services.
- **Merge strategies:**
  - *Merge commit* keeps full history.
  - *Squash* turns the whole PR into one clean commit on main. We use this.
  - *Rebase* gives linear history but rewrites commits. Never rebase shared branches.
- **Conventional Commits** (`feat:`, `fix:`, `chore:`) make history readable and allow automatic changelogs and version bumps.

### CI/CD
- **CI (Continuous Integration):** every push is built and tested automatically.
- **CD (Continuous Delivery/Deployment):** every green change on main (or every tag) is shipped automatically. We add that in step 9.
- **Quality gates** run fastest-first: lint (seconds) → types → tests. This is "fail fast".
- `concurrency: cancel-in-progress` saves CI minutes when you push twice quickly.
- `permissions: contents: read` follows **least privilege**. The workflow token can't push code.
- `uv sync --locked` fails if `pyproject.toml` and `uv.lock` disagree, so dependencies can't drift silently.

### Code-quality tooling
- **ruff:** linter + formatter in Rust, about 100× faster than flake8 + black. The `S` rules are bandit security checks (hard-coded passwords, `eval`, and similar).
- **mypy (basic mode):** static types catch bugs like `None` passed where a `str` is expected before runtime. That matters in large teams. We use basic mode plus `check_untyped_defs`. Strict mode would force types onto every third-party call (LangGraph, MCP), which costs time without much benefit in a 7-week project. That's a trade-off you can explain.
- **pytest + coverage:** coverage is a *floor*, not a goal. 100 % coverage doesn't mean correct code.
- **pre-commit vs CI:** pre-commit is a convenience for fast feedback and can be skipped with `--no-verify`. CI is the enforcement and can't be skipped.

### Why uv?
One tool replaces pyenv + venv + pip + pip-tools. It's fast thanks to Rust and a global cache, and it produces a cross-platform lockfile.

### 12-factor config
Settings come from environment variables (`APP_ENV`, API keys). The same Docker image runs in dev, staging and prod with different env vars. Secrets never live in git.

## 3. Likely interview questions

1. *Walk me through what happens when you open a PR in your project.*
   CI runs ruff, mypy and pytest on a fresh Ubuntu runner using the locked deps. Branch protection blocks merging until the run is green. Then I squash-merge and delete the branch.
2. *Merge vs rebase vs squash?* (See above. Mention that you never rewrite shared history.)
3. *What is a lockfile and why commit it?* Reproducibility: exact versions and hashes. Libraries sometimes skip committing one, but applications always should.
4. *Why a src layout?* It prevents accidentally importing from the working directory, so tests exercise the installed package.
5. *How do you keep secrets out of the repo?* `.gitignore`, `.env.example`, the `detect-private-key` hook, and later GitHub secrets plus keyless GitHub-to-Azure login (OIDC), so no long-lived keys exist at all.
6. *What's the difference between CI and CD?*
7. *Is 100 % coverage a good target?* No. It measures lines executed, not behaviour verified. Use it as a floor and test the risky paths.
8. *How would you speed up a slow CI pipeline?* Caching (uv cache), running jobs in parallel, fail-fast ordering, cancel-in-progress, splitting slow integration tests.

## 4. Do it yourself: commands

The files are already in `D:\AI projects\eu-compliance-copilot`. Run everything in **PowerShell** or **Git Bash** inside that folder.

### 4.1 One-time setup on your laptop
```powershell
# Install uv (Windows)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Git identity. Use your GitHub "noreply" email to keep your real email private:
# GitHub → Settings → Emails → copy the ...@users.noreply.github.com address
git config --global user.name  "Pramodkumar Shivanna"
git config --global user.email "<your-id>+pramod05edu-afk@users.noreply.github.com"
git config --global init.defaultBranch main
```

### 4.1b Add the CI config files
Claude's remote tools are not allowed to write CI/workflow files on your computer (a sensible
safety rule). Download `ci-config-files.zip` from the chat and extract it **into**
`D:\AI projects\eu-compliance-copilot`. You should then see `.github\workflows\ci.yml` and
`.pre-commit-config.yaml` in the folder. Open `ci.yml` and read it. You'll be asked about it.

### 4.2 Check that everything works locally
```powershell
cd "D:\AI projects\eu-compliance-copilot"
uv sync                       # installs Python 3.12 + deps into .venv
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest                 # expect: 2 passed, coverage 100%
uv run uvicorn compliance_copilot.api.main:app --reload
# open http://127.0.0.1:8000/health and http://127.0.0.1:8000/docs, then Ctrl+C
```

### 4.3 Create the GitHub repo
On github.com: **New repository** → name `eu-compliance-copilot` → **Public** →
**do not** add a README, .gitignore or license (we already have them) → Create.

### 4.4 Bootstrap commit on `main`
In a company, the repo owner makes one tiny initial commit. After that, everything goes through PRs.
```powershell
git init
git add README.md LICENSE .gitignore
git commit -m "chore: initial commit"
git remote add origin https://github.com/pramod05edu-afk/eu-compliance-copilot.git
git push -u origin main
```

### 4.5 Create the issue and milestone (on GitHub)
1. **Issues → Milestones → New milestone:** create `M1 – Evaluated retrieval`, `M2 – Deployed copilot` and `M3 – Quality & release`.
2. **Issues → New issue:** title `Set up project foundation: tooling, CI and workflow`. Add acceptance criteria (uv project, ruff/mypy/pytest pass, CI on PRs, PR/issue templates). Assign it to M1 and yourself. Note its number (probably **#1**).

### 4.6 Feature branch → commits → push
```powershell
git switch -c chore/project-foundation

uv run pre-commit install     # from now on, every commit is checked

git add pyproject.toml uv.lock .python-version .env.example
git commit -m "chore: add uv project config and locked dependencies"

git add src tests
git commit -m "feat: add FastAPI app skeleton with health endpoint and tests"

git add .pre-commit-config.yaml
git commit -m "chore: add pre-commit hooks for ruff and hygiene checks"

git add .github
git commit -m "ci: add GitHub Actions quality gate, PR/issue templates and Dependabot"

git add CONTRIBUTING.md docs
git commit -m "docs: add roadmap, contributing guide, ADR 0001 and step 0 guide"

git status                    # should be clean
git log --oneline             # 6 commits
git push -u origin chore/project-foundation
```
If a pre-commit hook *fixes* a file (for example trailing whitespace), the commit stops.
Just `git add` the file again and re-run the same `git commit`. This is normal.

### 4.7 Open the pull request
GitHub shows a yellow banner, **Compare & pull request**. Then:
- Base `main` ← compare `chore/project-foundation`
- Title: `chore: project foundation (tooling, CI, workflow)`
- Fill in the template and write `Closes #1`
- Create the PR, then open the **Checks** tab and watch CI run. It takes about 1 minute.

### 4.8 Protect `main` (after CI has run once)
**Settings → Branches → Add branch ruleset** (or "Add classic branch protection rule") for `main`:
- ✅ Require a pull request before merging (required approvals: **0**, because you're solo and can't approve your own PR)
- ✅ Require status checks to pass → select **quality-checks**
- ✅ Block force pushes
- Under **Settings → General → Pull Requests**: allow **squash merging** only, and tick **Automatically delete head branches**.

### 4.9 Merge and sync
On the PR: **Squash and merge**, then confirm. Then locally:
```powershell
git switch main
git pull                      # brings in the squashed commit
git branch -d chore/project-foundation
```

### 4.10 Tag the first version (v0.0.1; v0.1.0 is reserved for the first deploy in Step 4)
```powershell
git tag -a v0.0.1 -m "v0.0.1: project foundation"
git push origin v0.0.1
```

## 5. Done when
- [ ] CI badge in the README is green
- [ ] `main` is protected and a direct `git push` to main is rejected
- [ ] Issue #1 closed automatically by the merged PR
- [ ] Tag `v0.0.1` visible under **Releases/Tags**

**Next:** Step 1, ingesting the AI Act and the Cyber Resilience Act (DE + EN) from EUR-Lex.

Send me the "done when" check (link to the merged PR with green CI) for review before starting Step 1.
