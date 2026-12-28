# syntax=docker/dockerfile:1
# EU Compliance Copilot: production image.
#   docker build --secret id=embedding_api_key,env=EMBEDDING_API_KEY -t compliance-copilot .
#   docker run --rm -p 8000:8000 --env-file .env compliance-copilot
#
# Stage 1 (builder) installs dependencies, downloads + verifies the corpus, and bakes the
# dense index into the image, so the container starts fast and never needs EUR-Lex at
# runtime. Stage 2 (runtime) copies only what is needed to run. No local embedding model:
# queries are embedded with an API (Jina AI), which keeps the app under 512 MB (ADR 0007).

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# ---------- 1. builder ----------
FROM ${PYTHON_IMAGE} AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first: this layer is reused until pyproject.toml or uv.lock change.
# No dev tools and no "local" extra (fastembed + ONNX Runtime).
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

# Then our code, installed as a normal (non-editable) package.
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# Corpus: download from the EU Publications Office, parse, and check every hash against
# the committed manifest. A changed source document fails the build. Raw files are dropped.
# data/index is copied too when it exists (CI restores it from its cache).
COPY data ./data
RUN .venv/bin/copilot-ingest download \
 && .venv/bin/copilot-ingest parse \
 && .venv/bin/copilot-ingest verify \
 && rm -rf data/raw data/eval

# Dense index (data/index). Vectors whose fingerprint (model + chunk texts) matches are
# reused, so the embedding API is only called when the corpus or the model changed. The key
# is a BuildKit secret: available to this one command, never stored in a layer.
RUN --mount=type=secret,id=embedding_api_key,env=EMBEDDING_API_KEY \
    .venv/bin/python -c "from compliance_copilot.api.main import get_retrievers; get_retrievers()" \
 && chmod -R a+rX /app/.venv /app/data

# ---------- 2. runtime ----------
FROM ${PYTHON_IMAGE} AS runtime
# The commit this image was built from; shown by /health so a deploy can check it is live.
ARG GIT_SHA=dev
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --from=builder --chown=app:app /app/data /app/data

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    WARMUP=true \
    PORT=8000 \
    GIT_SHA=${GIT_SHA}

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"]

# --proxy-headers: trust X-Forwarded-For from the platform's load balancer (Render).
CMD ["sh", "-c", "exec uvicorn compliance_copilot.api.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
