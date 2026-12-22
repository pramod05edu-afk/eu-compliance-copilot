# ADR 0006: Container image

- Status: accepted
- Date: 2026-12-22

## Context

Step 4 deploys the copilot to a container platform (Azure Container Apps, with Hugging Face Spaces
as the fallback). The image must start fast enough for scale-to-zero, behave the same everywhere, and not
depend on EUR-Lex or Hugging Face being reachable at runtime.

## Decision

1. **Multi-stage build.** The `builder` stage has uv, the build cache and the raw downloads. The `runtime` stage
   gets only the virtual environment, the processed corpus, the index and the model. uv installs
   from `uv.lock` (`--locked`), so the image has exactly the tested dependency versions.
2. **Bake data into the image at build time.** The corpus is downloaded and **verified against
   `data/manifest.json`** during the build, so a changed source document fails the build. The embedding model
   and the dense index are built then too. At runtime `HF_HUB_OFFLINE=1`, and the only outbound call
   is to the LLM API.
3. **Layer order for caching.** Dependencies → code → corpus → model/index. A code-only change
   reuses the dependency layer. CI uses the GitHub Actions cache (`type=gha`).
4. **Secure defaults.** It runs as a non-root user (uid 10001), and `.dockerignore` keeps `.env`, `.git`, tests and
   data caches out. No secret is used or stored at build time. `LLM_API_KEY` comes at runtime from the
   platform's secret store.
5. **Probes.** `/health` (liveness, instant) and `/ready` (indexes loaded). `WARMUP=true` loads the
   indexes at startup *without* needing the LLM key, so a missing key gives a clear 503 instead of a crash.
6. **CI.** The `docker-build` job builds every PR and smoke-tests the image with
   `--network none`: it checks `/ready`, `/health`, the 503 without a key, and the non-root user. On `main` and on `v*` tags it pushes
   to `ghcr.io/pramod05edu-afk/eu-compliance-copilot` with `sha-…`, `main` and semver tags.

## Consequences

- Measured: the image is about 1.05 GB, healthy about 10 s after start, and uses about 650 MB of RAM. That rules out 512 MB free
  plans (Render free). It fits Container Apps (0.5 vCPU / 1 GiB) and HF Spaces (16 GB).
- Rebuilding the image re-downloads the corpus. If the EU republishes a document, the build fails on the
  manifest check, which is intended: data changes must be reviewed like code changes.
- Most of the size is the model and ONNX Runtime. If it matters later: a quantized model, or a remote
  embedding API.
