# ADR 0008: A small LangGraph agent with one query-rewrite retry

- Status: accepted
- Date: 2026-12-29
- Builds on: ADR 0005 (grounded answers)

## Context

The Step 4 pipeline makes one pass: retrieve, answer, check citations. It fails when the
question's words are not the law's words. Issue #19: "Do I have to tell users they are talking
to a chatbot?" The AI Act never says "chatbot"; Article 50 talks about "AI systems intended to
interact directly with natural persons". BM25 cannot match that, dense search ranks it too low,
so the model gets no Article 50 and refuses.

Constraints: free LLM tier (Groq, limited requests per minute and day), 0.1 CPU and 512 MB on
Render, answers in about 1-3 seconds.

## Decision

Wrap the existing building blocks (`AnswerService.retrieve/draft/finish`) in a LangGraph
`StateGraph` with five nodes:

| Node | How | Why |
|---|---|---|
| route | rules | language + "does the question name exactly one law?" Costs nothing, easy to test |
| retrieve | hybrid search | on a retry, new results first, old ones behind them (never worse than try 1) |
| answer | 1 LLM call | the Step 4 grounded prompt and strict schema, unchanged |
| verify | rules | ok only if the answer cites at least one provision we retrieved |
| rewrite | 1 small LLM call | restate in legal vocabulary, or say "out of scope" and stop |

At most **one** rewrite, so at most **three** LLM calls per question. Questions that work today
still use exactly one call. `ANSWER_MODE=pipeline` keeps the old behaviour.

## Alternatives considered

- **Always rewrite first (HyDE / multi-query):** better recall on hard questions, but doubles LLM
  calls for every question, including the ~90% that already work. Rejected for the free quota.
- **Let the LLM decide every step (ReAct with tools):** flexible, but more calls, less predictable
  latency, harder to test. Our flow is fixed; only one branch needs judgement.
- **A synonym list ("chatbot" → Art. 50):** cheap and deterministic, but it only fixes the cases
  we think of. Could be added later as a route rule.
- **Plain Python loop instead of LangGraph:** would work for this size. LangGraph gives a typed
  state, a graph we can draw (Mermaid), and a standard shape for the tracing in Step 6. It costs
  about 30 MB RAM (measured: import 64 MB → 95 MB).

## Consequences

- Refusals for out-of-scope questions now cost 2 LLM calls (answer + rewrite) instead of 1.
- The API response gains `steps` (e.g. `route > retrieve > answer > verify:ok`) and
  `rewritten_query`, which makes the agent's path visible to users, logs and tests.
- The retrieval eval gate is unchanged (it measures the retriever, not the agent). Measuring the
  agent end to end is part of Step 6 (LLM-as-judge).
