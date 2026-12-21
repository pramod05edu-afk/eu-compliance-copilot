"""Run labelled questions through retrievers and compute metrics.

Metrics are computed on provision ids (what the copilot cites), not on chunks.
Unanswerable questions are counted but not scored here: they test refusals in Step 4.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from compliance_copilot.evaluation.dataset import Question
from compliance_copilot.evaluation.metrics import mean, recall_at_k, reciprocal_rank
from compliance_copilot.retrieval.base import Retriever, top_provisions

SEARCH_DEPTH = 50  # chunks fetched per question before collapsing to provisions
MRR_CUTOFF = 10


@dataclass
class Miss:
    """A question whose relevant provisions were not all in the top k."""

    question: Question
    retrieved: list[str]


@dataclass
class MethodResult:
    """Metrics for one retrieval method."""

    recall: dict[str, float]  # per language, plus "all"
    mrr: float
    misses: list[Miss] = field(default_factory=list)

    def metrics(self) -> dict[str, float]:
        """Flat view used by the gate: recall_en, recall_de, recall_all, mrr."""
        flat = {f"recall_{lang}": value for lang, value in self.recall.items()}
        flat["mrr"] = self.mrr
        return flat


def evaluate_method(
    retrievers: Mapping[str, Retriever], questions: list[Question], k: int
) -> MethodResult:
    """Score one method; ``retrievers`` maps language -> retriever."""
    recalls: dict[str, list[float]] = {}
    ranks: list[float] = []
    misses: list[Miss] = []
    for q in questions:
        if not q.answerable:
            continue
        hits = retrievers[q.lang].search(q.question, k=SEARCH_DEPTH)
        provisions = top_provisions(hits, k=max(k, MRR_CUTOFF))
        recall = recall_at_k(provisions, q.relevant, k)
        recalls.setdefault(q.lang, []).append(recall)
        ranks.append(reciprocal_rank(provisions[:MRR_CUTOFF], q.relevant))
        if recall < 1.0:
            misses.append(Miss(q, provisions[:k]))
    recall_by_lang = {lang: mean(values) for lang, values in sorted(recalls.items())}
    recall_by_lang["all"] = mean([v for values in recalls.values() for v in values])
    return MethodResult(recall=recall_by_lang, mrr=mean(ranks), misses=misses)


def evaluate(
    retrievers_by_lang: Mapping[str, Mapping[str, Retriever]],
    questions: list[Question],
    methods: list[str],
    k: int,
) -> dict[str, MethodResult]:
    """Score every method. ``retrievers_by_lang[lang][method]`` is a retriever."""
    return {
        method: evaluate_method(
            {lang: by_method[method] for lang, by_method in retrievers_by_lang.items()},
            questions,
            k,
        )
        for method in methods
    }


def counts(questions: list[Question]) -> dict[str, int]:
    """Answerable questions per language."""
    result: dict[str, int] = {}
    for q in questions:
        if q.answerable:
            result[q.lang] = result.get(q.lang, 0) + 1
    return result


def format_table(results: Mapping[str, MethodResult], k: int, n_by_lang: Mapping[str, int]) -> str:
    """Markdown table, ready to paste into a PR or the README."""
    langs = sorted(n_by_lang)
    header = " | ".join(f"Recall@{k} {lang.upper()} (n={n_by_lang[lang]})" for lang in langs)
    lines = [
        f"| Method | {header} | Recall@{k} all | MRR@{MRR_CUTOFF} |",
        "|---|" + "---|" * (len(langs) + 2),
    ]
    for method, result in results.items():
        cells = " | ".join(f"{result.recall.get(lang, 0.0):.3f}" for lang in langs)
        lines.append(f"| {method} | {cells} | {result.recall['all']:.3f} | {result.mrr:.3f} |")
    return "\n".join(lines)


def format_misses(result: MethodResult) -> str:
    """Markdown list of missed questions: the starting point for error analysis."""
    if not result.misses:
        return "No misses."
    lines = []
    for miss in result.misses:
        q = miss.question
        lines.append(
            f"- `{q.id}` {q.question}  \n  expected {', '.join(q.relevant)}; "
            f"got {', '.join(miss.retrieved) or 'nothing'}"
        )
    return "\n".join(lines)
