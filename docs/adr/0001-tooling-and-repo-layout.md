# ADR 0001: Tooling and repository layout

- **Status:** Accepted
- **Date:** 2026-12-09

## Context
We need a reproducible Python setup that is fast in CI, catches mistakes before
review, and looks like a professional codebase.

## Decision
- **uv** for Python version, virtualenv and dependency locking (`uv.lock`).
- **src layout** (`src/compliance_copilot`) so tests run against the installed package, not loose files.
- **ruff** for linting and formatting (replaces flake8, isort, black, and bandit-style security rules).
- **mypy** in basic mode (+ `check_untyped_defs`) for type checking. Strict mode is deferred: it adds friction with untyped third-party libraries (LangGraph, MCP SDK) inside a 7-week timeline.
- **pytest + pytest-cov** with a coverage floor of 80 %.
- **pre-commit** runs the fast checks locally; **GitHub Actions** runs everything on each PR.
- **GitHub Flow** with protected `main`, squash merges and Conventional Commits.

## Alternatives considered
- Poetry or pip-tools: slower and need more config; uv is one tool and much faster in CI.
- Flat layout: simpler, but it hides packaging bugs until deployment.
- GitFlow (develop/release branches): too heavy for a one-person, continuously deployed service.

## Consequences
Contributors need uv installed. CI installs exactly the locked versions, so
"works on my machine" problems show up at PR time instead of in production.
