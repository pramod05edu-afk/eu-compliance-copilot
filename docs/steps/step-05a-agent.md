# Step 5a: An agent that retries with the law's own words

**Goal:** turn the one-pass answer pipeline into a small agent that notices a failed answer,
rewrites the question in legal vocabulary and tries once more.

**Time:** about 4 hours. **Branch:** `feat/agent`. **Milestone:** M2 – Deployed copilot.
**Fixes:** issue #19 ("chatbot" → Art. 50).

**Done when:** `uv run copilot-ask "Do I have to tell users they are talking to a chatbot?"`
answers with a citation of **AI Act Art. 50** and prints `rewrite` in its steps, CI is green, and
the live URL shows the same after the merge.

---

## 1. The problem (tell this story in interviews)

Ask the live copilot *"Do I have to tell users they are talking to a chatbot?"* and it refuses.
The answer is Article 50, but the AI Act never says "chatbot". It says *"AI systems intended to
interact directly with natural persons"*. BM25 matches words, so it can't find it. Dense search
ranks it too low. The model gets no Article 50, so (correctly!) it refuses.

This is the **vocabulary gap**: users speak everyday language, laws speak legal language.

*Interview line:* "My eval showed retrieval at 0.98 Recall@5, but live testing found a class of
failures the golden set didn't cover: colloquial words. Instead of rewriting every query, which
doubles LLM cost, I made the system detect its own failure and retry once with a rewritten query."

### What live testing taught us
- With the Jina embeddings (Step 4c), the chatbot question already finds Art. 50 on the first
  try. The retry is a safety net for the next vocabulary gap.
- "Can my HR software read employees' moods from their faces?" (the answer is Art. 5(1)(f):
  emotion recognition at work is banned) failed even after the retry. The rewritten query began
  with *"AI system intended to interact directly with natural persons"*: the model had copied
  the **example from our prompt**, so search found Art. 50 again. Fix: examples on unrelated
  topics, marked "style only, never reuse their words". BM25 with a clean rewrite ("emotion
  recognition systems, workplace, prohibited AI practices") ranks Art. 5 first.
- *Interview line:* "Few-shot examples leak. The model copied my example wording into an
  unrelated query, so I made the examples deliberately off-topic."

## 2. What we built

```
route ──> retrieve ──> answer ──> verify ──ok──────────────────────────> answer + citations
             ^                       │
             │                       └─ no citable answer, 1st try ─> rewrite
             └──────────── legal wording ─────────────────────────────────┘
                                                    out of scope ──> refusal
```

| File | What it does |
|------|--------------|
| `agent/graph.py` | `CopilotAgent`: the LangGraph `StateGraph`, same `answer(question, lang)` as before |
| `agent/routing.py` | Rules: does the question name exactly one law? Then search only that law |
| `agent/rewrite.py` | One small LLM call with a strict schema: `{in_scope, query}` |
| `answer/service.py` | Split into reusable blocks: `retrieve`, `draft` (LLM + citation check), `finish` |
| `answer/models.py` | The response gains `steps` and `rewritten_query` |
| `api/main.py`, `config.py` | `ANSWER_MODE=agent` (default) or `pipeline` |
| `answer/cli.py` | Prints the steps and the rewritten query |
| `tests/agent/test_agent.py` | 13 tests with a scripted fake LLM, no network |
| `docs/adr/0008-…` | The decision record |
| `README.md` | Agent diagram; also the **Jina results table** that was missing from PR #32 |

## 3. Concepts (interview depth)

### Pipeline vs agent
A **pipeline** runs fixed steps once. An **agent** decides what to do next based on what happened.
Ours is a *constrained* agent: the path is a fixed graph, and only one branch (after `verify`)
depends on the result. That is on purpose: predictable cost, predictable latency, easy to test.

### Why LangGraph
LangGraph models an agent as a **state machine**: nodes are functions that read the state and
return updates; edges (some conditional) decide the next node. You get a typed state
(`AgentState`), a drawable graph (`agent.mermaid()`), and later (Step 6) one trace per node.
A plain `while` loop would also work at this size. Say that honestly in interviews, and say why
you still chose the framework: it's what the job ads ask for, and it scales to more branches.

### Rules where you can, LLM where you must
`route` and `verify` are plain code: free, instant, 100% testable. Only `rewrite` needs language
understanding, so only it calls the LLM. This is a common pattern in production agents.

### Bounded retries
Every loop needs a budget. `MAX_REWRITES = 1` means at most 3 LLM calls (answer, rewrite, answer).
Without a budget, an agent on a free tier can burn the daily quota in a few bad questions.

### Never worse than the first try
On the retry, new search results go first and the old ones fill the space behind them. So the
second attempt sees everything the first saw, plus what the better query found.

### Graceful failure
If the rewrite call fails (rate limit, bad JSON), the agent returns the first attempt's refusal
instead of a 500 error. If the rewrite says "out of scope" (e.g. a GDPR question), it stops without
a second answer call.

### Testing an agent without an LLM
`ScriptedLLM` returns a list of canned replies in order: refuse, then rewrite, then answer. The
tests check the exact `steps` path and the number of LLM calls. Every branch is covered, offline.

## 4. Your steps

### 4.1 Branch and files
```powershell
git switch main
git pull
git switch -c feat/agent
```
I copy the files into your folder. Then:
```powershell
uv sync
uv run pytest -q
uv run ruff check .
uv run mypy
```

### 4.2 Try it live (your Groq key in `.env`)
```powershell
uv run copilot-ask "Do I have to tell users they are talking to a chatbot?"
uv run copilot-ask "Which AI practices are prohibited?"
uv run copilot-ask "How much can a GDPR fine be?"
```
Expected: the first one shows `(searched again as: …)`, cites **Article 50**, and its steps end in
`rewrite > retrieve > answer > verify:ok`. The second needs one try (`verify:ok`). The third is
refused (`rewrite:out_of_scope` or a second `verify:not_answerable`). Send me all three outputs.

### 4.3 Issue and commits
Move issue **#19** to milestone **M2** (it is fixed here). Then:
```powershell
git add src/compliance_copilot/answer/service.py src/compliance_copilot/answer/models.py tests/answer/test_service.py
git commit -m "refactor(answer): split the pipeline into retrieve, draft and finish"

git add src/compliance_copilot/agent tests/agent pyproject.toml uv.lock
git commit -m "feat(agent): LangGraph agent that rewrites the query and retries once"

git add src/compliance_copilot/api/main.py src/compliance_copilot/config.py src/compliance_copilot/answer/cli.py tests/api/test_ask.py tests/answer/test_cli.py
git commit -m "feat(api): answer with the agent by default (ANSWER_MODE)"

git add README.md docs
git commit -m "docs: ADR 0008, step 5a guide and the Jina results table"

git status   # should be clean
git push -u origin feat/agent
```
(If `tests/answer/test_service.py` has no changes, git just skips it.)

### 4.4 PR and merge
Open the PR with `Closes #19`, paste your three outputs from 4.2 under "How was it tested?",
check **Files changed**, wait for the 3 checks, merge. The deploy job ships it. Then try the
chatbot question on the live URL.

## 5. Interview questions

1. *What makes this an agent and not a pipeline?* It chooses its next step from the result of the
   last one (verify → done or rewrite). The path isn't fixed in advance.
2. *Why not let the LLM plan everything (ReAct)?* More calls, unpredictable latency, harder to
   test. Our flow is known; only one decision needs judgement.
3. *How do you stop an agent from looping forever?* A retry budget in the state
   (`rewrites < MAX_REWRITES`). At most 3 LLM calls.
4. *Why not always rewrite the query?* It would double cost and latency for the ~90% of questions
   that already work. We only pay when the first try fails.
5. *How do you know the rewrite helps and doesn't hurt?* The retry keeps the first results behind
   the new ones, and the tests check that. End-to-end quality gets measured in Step 6 with an LLM judge.
6. *What if the rewrite itself is prompt-injected?* The question is wrapped as data, the output is a
   strict schema, and the rewritten query is only used for search. The answer step still sees the
   original question and must cite retrieved provisions.
7. *What does LangGraph give you over a while loop?* Typed state, conditional edges, a graph you can
   draw, and per-node tracing. At this size a loop would work, and it's fine to say so.
