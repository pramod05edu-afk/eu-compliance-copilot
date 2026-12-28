"""Command line entry point: ``copilot-eval {report,gate,baseline}``.

    uv run copilot-eval report      # all methods on the golden set, plus the misses of "hybrid"
    uv run copilot-eval gate        # CI: fail (exit 1) if the shipped method drops below baseline
    uv run copilot-eval baseline    # after an intended improvement: rewrite the baseline file

In GitHub Actions the gate also writes its table to the job summary ($GITHUB_STEP_SUMMARY).
"""

import argparse
import os
from collections.abc import Sequence
from pathlib import Path

from compliance_copilot.evaluation.dataset import Question, load_questions
from compliance_copilot.evaluation.gate import (
    Baseline,
    compare,
    format_checks,
    load_baseline,
    write_baseline,
)
from compliance_copilot.evaluation.harness import (
    MethodResult,
    counts,
    evaluate,
    format_misses,
    format_table,
)
from compliance_copilot.retrieval.embeddings import Embedder
from compliance_copilot.retrieval.pipeline import (
    DEFAULT_EMBEDDER,
    METHODS,
    build_retrievers,
    make_embedder,
)

DEFAULT_BASELINE = Path("data/eval/baseline.json")
DEFAULT_TOLERANCE = {"recall_all": 0.02, "mrr": 0.02, "recall_en": 0.04, "recall_de": 0.06}


def _run(
    data_dir: Path, questions: list[Question], embedder: Embedder, methods: list[str], k: int
) -> dict[str, MethodResult]:
    langs = sorted({q.lang for q in questions})
    prefetch = getattr(embedder, "prefetch_queries", None)
    if prefetch is not None:  # API embedders: all queries in a few batch calls, not 80 single ones
        prefetch([q.question for q in questions])
    retrievers = {lang: build_retrievers(data_dir, lang, embedder) for lang in langs}
    return evaluate(retrievers, questions, methods, k)


def _summary(markdown: str) -> None:
    """Print, and append to the GitHub Actions job summary when running in CI."""
    print(markdown)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(markdown + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="copilot-eval")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--embedder", default=DEFAULT_EMBEDDER)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("report", help="all methods + misses of the shipped method")
    report.add_argument("--questions", type=Path, default=Path("data/eval/golden.jsonl"))
    report.add_argument("--k", type=int, default=5)
    sub.add_parser(
        "gate", help="compare the shipped method with the baseline; exit 1 on regression"
    )
    new = sub.add_parser("baseline", help="write the current metrics as the new baseline")
    new.add_argument("--questions", type=Path, default=Path("data/eval/golden.jsonl"))
    new.add_argument("--method", choices=METHODS, default="hybrid")
    new.add_argument("--k", type=int, default=5)
    args = parser.parse_args(argv)

    embedder = make_embedder(args.embedder)

    if args.command == "report":
        questions = load_questions(args.questions)
        results = _run(args.data_dir, questions, embedder, list(METHODS), args.k)
        unanswerable = sum(not q.answerable for q in questions)
        print(format_table(results, args.k, counts(questions)))
        print(f"\n{unanswerable} unanswerable questions are not scored (used for refusals).")
        print("\nMisses of `hybrid`:\n" + format_misses(results["hybrid"]))
        return 0

    if args.command == "baseline":
        questions = load_questions(args.questions)
        result = _run(args.data_dir, questions, embedder, [args.method], args.k)[args.method]
        baseline = Baseline(
            questions=args.questions.as_posix(),
            method=args.method,
            k=args.k,
            metrics={name: round(value, 4) for name, value in result.metrics().items()},
            tolerance=DEFAULT_TOLERANCE,
        )
        write_baseline(baseline, args.baseline)
        print(f"Wrote {args.baseline}: {baseline.metrics}")
        return 0

    baseline = load_baseline(args.baseline)
    questions = load_questions(Path(baseline.questions))
    result = _run(args.data_dir, questions, embedder, [baseline.method], baseline.k)[
        baseline.method
    ]
    checks = compare(baseline, result.metrics())
    passed = all(check.passed for check in checks)
    verdict = "passed" if passed else "FAILED: retrieval got worse than the baseline"
    _summary(f"## Eval gate ({baseline.method}, Recall@{baseline.k}): {verdict}\n")
    _summary(format_checks(checks))
    if not passed:
        _summary("\n### Misses\n" + format_misses(result))
    return 0 if passed else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
