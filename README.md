# EU Compliance Copilot

[![CI](https://github.com/pramod05edu-afk/eu-compliance-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/pramod05edu-afk/eu-compliance-copilot/actions/workflows/ci.yml)

A bilingual (German / English) assistant that answers questions about EU product
regulations (EU AI Act and Cyber Resilience Act) with exact article citations.
Its quality is measured by an evaluation suite that runs on every pull request,
and it is deployed on Azure Container Apps.

> Research demo, not legal advice.

> Status: **Step 0, foundation.** See [docs/ROADMAP.md](docs/ROADMAP.md) for the full plan.

## Quick start

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # create .venv and install locked dependencies
uv run pre-commit install    # run lint/format checks on every commit
uv run pytest                # run the test suite
uv run uvicorn compliance_copilot.api.main:app --reload   # http://127.0.0.1:8000/health
```

## Project layout

```
src/compliance_copilot/   application code (src layout)
  api/                    FastAPI service
tests/                    pytest tests
docs/                     roadmap, step guides, architecture decision records
.github/                  CI workflow, PR and issue templates, Dependabot
```

## Development workflow

See [CONTRIBUTING.md](CONTRIBUTING.md): GitHub Flow, Conventional Commits, PR checklist.

## License

MIT
