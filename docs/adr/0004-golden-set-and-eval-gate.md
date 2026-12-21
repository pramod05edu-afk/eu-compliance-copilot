# ADR 0004: Golden set and CI eval gate

- Status: accepted
- Date: 2026-12-21

## Context

Retrieval quality can silently get worse with any change: chunking, tokenisation, weights,
a dependency bump. Unit tests check that code runs, not that answers stay good.

## Decision

1. **Two question sets.** `dev.jsonl` (26) is used for tuning and error analysis.
   `golden.jsonl` (80: 60 EN, 20 DE, 10 unanswerable) is held out. Each change is checked on
   it once, never tuned against it. A test makes sure the two sets don't share questions.
2. **Labels are provision ids** (`ai_act:art:5`), identical in EN and DE, and checked against
   the text of each provision.
3. **Committed baseline.** `data/eval/baseline.json` stores the shipped method's metrics.
   It changes only through a reviewed PR (`copilot-eval baseline`), so the bar moves on purpose.
4. **Gate with tolerance.** CI fails if a metric drops more than its allowed amount:
   0.02 for overall Recall@5 and MRR (about one question of 70), 0.04 for EN and 0.06 for DE,
   since a single DE question is worth 0.056.
5. **Separate CI job** `eval-gate`, which runs in parallel with `quality-checks` and is a
   required status check. The model and the embedding index are cached between runs.
6. **Recital weight 0.5** after fusion. Tuned on dev: Recall@5 went from 0.885 to 0.962.
   Confirmed on golden: from 0.829 to 0.893.

## Consequences

- A PR that breaks retrieval turns CI red, and the job summary lists the questions that now fail.
- The gate costs roughly 1 to 3 minutes of CI time per PR. That's free for a public repo.
- 80 questions written by one person is still small and can be biased. Step 6 adds LLM-judged
  answer quality, and more questions can be added at any time with a baseline update.
- Unanswerable questions are not scored for retrieval. They test refusals in Step 4.
