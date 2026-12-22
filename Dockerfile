# syntax=docker/dockerfile:1
# EU Compliance Copilot: production image.
#   docker build -t compliance-copilot .
#   docker run --rm -p 8000:8000 --env-file .env compliance-copilot
#
# Stage 1 (builder) installs dependencies, downloads + verifies the corpus, and bakes the
# embedding model and index into the image, so the container starts fast and never needs
# Hugging Face or EUR-Lex at runtime. Stage 2 (runtime) copies only what is needed to run.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# ---------- 1. builder ----------
FROM ${PYTHON_IMAGE} AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    FASTEMBED_CACHE_PATH=/app/models
WORKDIR /app

# Dependencies first: this layer is reused until pyproject.toml or uv.lock change.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

# Then our code, installed as a normal (non-editable) package.
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# Corpus: download from the EU Publications Office, parse, and check every hash against
# the committed manifest. A changed source document fails the build. Raw files are dropped.
COPY data/manifest.json ./data/manifest.json
RUN .venv/bin/copilot-ingest download \
 && .venv/bin/copilot-ingest parse \
 && .venv/bin/copilot-ingest verify \
 && rm -rf data/raw

# Embedding model + dense index (data/index), built once at image build time.
RUN .venv/bin/python -c "from compliance_copilot.api.main import get_retrievers; get_retrievers()"

# ---------- 2. runtime ----------
FROM ${PYTHON_IMAGE} AS runtime
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --from=builder --chown=app:app /app/data /app/data
COPY --from=builder --chown=app:app /app/models /app/models

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/app/models \
    HF_HUB_OFFLINE=1 \
    APP_ENV=production \
    WARMUP=true \
    PORT=8000

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"]

# --proxy-headers: trust X-Forwarded-For from the platform's ingress (Azure, HF Spaces).
CMD ["sh", "-c", "exec uvicorn compliance_copilot.api.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
