"""Command line entry point: ``copilot-retrieval {compare,search}``.

uv run copilot-retrieval compare            # Recall@5 of every method on the dev set
uv run copilot-retrieval search "Welche KI-Praktiken sind verboten?" --lang de
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from compliance_copilot.evaluation.dataset import load_questions
from compliance_copilot.evaluation.harness import counts, evaluate, format_table
from compliance_copilot.ingest.sources import LANGUAGES
from compliance_copilot.retrieval.pipeline import (
    DEFAULT_EMBEDDER,
    METHODS,
    build_retrievers,
    make_embedder,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="copilot-retrieval")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument(
        "--embedder",
        default=DEFAULT_EMBEDDER,
        help='fastembed model name, or "hashing" for a fast non-semantic test embedder',
    )
    sub = parser.add_subparsers(dest="command", required=True)
    compare = sub.add_parser("compare", help="Recall@k of every retrieval method")
    compare.add_argument("--questions", type=Path, default=Path("data/eval/dev.jsonl"))
    compare.add_argument("--k", type=int, default=5)
    search = sub.add_parser("search", help="show the top results for one query")
    search.add_argument("query")
    search.add_argument("--lang", choices=sorted(LANGUAGES), default="en")
    search.add_argument("--method", choices=METHODS, default="hybrid")
    search.add_argument("--k", type=int, default=5)
    args = parser.parse_args(argv)

    embedder = make_embedder(args.embedder)
    if args.command == "search":
        retriever = build_retrievers(args.data_dir, args.lang, embedder)[args.method]
        for rank, hit in enumerate(retriever.search(args.query, k=args.k), start=1):
            preview = hit.chunk.text.replace("\n", " ")[:120]
            print(f"{rank}. [{hit.chunk.provision_id}] {hit.score:.3f}  {hit.chunk.heading}")
            print(f"   {preview}…")
        return 0

    questions = load_questions(args.questions)
    langs = sorted({q.lang for q in questions})
    retrievers = {lang: build_retrievers(args.data_dir, lang, embedder) for lang in langs}
    results = evaluate(retrievers, questions, list(METHODS), args.k)
    print(format_table(results, args.k, counts(questions)))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
