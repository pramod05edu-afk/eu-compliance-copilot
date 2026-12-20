# ADR 0002: Data sourcing and lineage

- **Status:** Accepted
- **Date:** 2026-12-19

## Context
We need the official German and English texts of the AI Act (32024R1689) and the
Cyber Resilience Act (32024R2847), split into citable units, in a way that CI can
reproduce and verify.

## Decision
- Download from the **EU Publications Office Cellar API** using content negotiation
  (`Accept: application/xhtml+xml`, `Accept-Language: eng|deu`). We do not scrape
  EUR-Lex web pages, which are protected against automated access.
- Split by the Official Journal's own ids (`art_N`, `rct_N`, `anx_X`) into `Provision`
  records with a language-independent id such as `ai_act:art:5`. Annexes are included.
- Keep raw and processed files out of git. Commit `data/manifest.json` with source
  URL, SHA-256 and counts for every file. CI downloads, parses and runs
  `copilot-ingest verify` on every PR.

## Alternatives considered
- Scraping EUR-Lex HTML: blocked by a bot challenge, and against the site's intent.
- Committing the data to git: 4 MB of churn per update, and it hides where the data came from.
- DVC or LakeFS: the right tools at scale, but overkill for four files.

## Consequences
CI depends on the Publications Office being reachable (with retries). If the EU
publishes a new consolidated version, verification fails until someone updates the
manifest in a reviewed PR, which is intended.
