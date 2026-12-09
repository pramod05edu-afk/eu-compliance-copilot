# Contributing

## Workflow: GitHub Flow
1. Every change starts from an **issue**.
2. Create a branch from an up-to-date `main`:
   `feat/<short-name>`, `fix/…`, `chore/…`, `docs/…`, `ci/…`, `test/…`
3. Make small commits using **Conventional Commits**:
   - `feat: add BM25 retriever`
   - `fix: handle empty query in /ask`
   - `test: add golden-set loader tests`
   - `chore: bump ruff to 0.8.4`
4. Push the branch and open a **pull request** to `main`. Fill in the template and write `Closes #<issue>`.
5. CI must be green. Review your own diff on GitHub before merging.
6. **Squash and merge**, then delete the branch.

## Rules
- `main` is protected: no direct pushes.
- Never commit secrets. Use `.env` (git-ignored) and `.env.example` for documentation.
- New behaviour needs tests. Coverage must stay ≥ 80 %.
- Significant design decisions get an ADR in `docs/adr/`.

## Local checks
```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```
