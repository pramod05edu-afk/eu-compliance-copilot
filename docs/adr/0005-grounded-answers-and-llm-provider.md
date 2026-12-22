# ADR 0005: Grounded answers, citation checking and the LLM provider

- Status: accepted
- Date: 2026-12-22

## Context

Step 4 turns retrieved provisions into an answer. The answer must cite real provisions,
refuse when the corpus doesn't cover the question, run for €0, and survive a public URL.

## Decision

1. **Provider behind one protocol.** `LLMClient.complete_json(system, user, schema)`.
   The only implementation is a small `httpx` client for the OpenAI-compatible
   `/chat/completions` API. Provider = config (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`).
   Default: **Groq free tier, `openai/gpt-oss-20b`**, with no credit card. Groq retired its Llama models
   during 2026 and changes free limits often, so nothing in the code depends on Groq.
2. **Strict structured output.** We send a JSON schema with `strict: true`. The `citations`
   items are an `enum` of the provision ids in the context, so with constrained decoding the model
   *cannot* cite an id it wasn't given.
3. **Defence in depth anyway.** Groq's strict decoding intermittently fails with HTTP 400
   `json_validate_failed` and an empty generation (seen in our first live test). The client retries
   strict mode once, then falls back to JSON mode, with the schema in the prompt. In every case the server
   re-validates the output with Pydantic and drops any citation that wasn't retrieved.
4. **Refusal policy.** The API refuses (`refused: true` with a reason) when nothing was retrieved,
   when the model says it can't answer from the context, or when no valid citation survives.
   A refusal is a correct outcome, not an error.
5. **Small context.** 6 provisions × 2 chunks, ≤ 6,000 characters (about 1,800 tokens max on the golden
   set). That keeps cost, latency and free-tier token limits under control.
6. **Public-URL protection.** Questions are capped at 500 characters (Pydantic, 422). There's a sliding
   window of 5 requests per minute per client IP, plus a **global cap of 200 per day** that protects the
   free LLM quota (both 429 with `Retry-After`). LLM errors map to 502, and a missing key to 503.

## Consequences

- Swapping to Gemini or OpenAI is two environment variables. Tests never call a real LLM
  (a fake client and `httpx.MockTransport`).
- In-memory rate limiting is correct only for a single replica. That's fine for Container Apps with
  `maxReplicas: 1`. Use Redis or an API gateway beyond that.
- Retrieval misses still cap answer quality: 7% of answerable golden questions have no correct
  provision in the context. Answer faithfulness is measured in Step 6 (LLM-as-judge).
- `X-Forwarded-For` can be spoofed, so the per-IP limit is a courtesy limit. The global daily cap is the real budget guard.
