"""Command line entry point: ``copilot-retrieval {compare,search}``.

uv run copilot-retrieval compare            # Recall@5 for BM25, dense and hybrid
uv run copilot-retrieval search "Welche KI-Praktiken sind verboten?" --lang de
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from compliance_copilot.evaluation.dataset import Question, load_questions
from compliance_copilot.evaluation.metrics import mean, recall_at_k, reciprocal_rank
from compliance_copilot.ingest.parse import read_jsonl
from compliance_copilot.ingest.sources import LANGUAGES, REGULATIONS
from compliance_copilot.retrieval.base import Retriever, top_provisions
from compliance_copilot.retrieval.bm25 import BM25Retriever
from compliance_copilot.retrieval.chunking import Chunk, chunk_all
from compliance_copilot.retrieval.dense import DenseRetriever
from compliance_copilot.retrieval.embeddings import Embedder, FastEmbedEmbedder, HashingEmbedder
from compliance_copilot.retrieval.hybrid import HybridRetriever

METHODS = ("bm25", "dense", "hybrid")


def load_chunks(data_dir: Path, lang: str) -> list[Chunk]:
    """All chunks of every regulation in one language."""
    provisions = []
    for regulation in REGULATIONS:
        provisions.extend(read_jsonl(data_dir / "processed" / f"{regulation.key}_{lang}.jsonl"))
    return chunk_all(provisions)


def build_retrievers(data_dir: Path, lang: str, embedder: Embedder) -> dict[str, Retriever]:
    """BM25, dense and hybrid retrievers over one language."""
    chunks = load_chunks(data_dir, lang)
    bm25 = BM25Retriever(chunks, lang)
    dense = DenseRetriever(chunks, embedder, cache_dir=data_dir / "index")
    return {"bm25": bm25, "dense": dense, "hybrid": HybridRetriever([bm25, dense])}


def evaluate(
    retrievers_by_lang: dict[str, dict[str, Retriever]], questions: list[Question], k: int
) -> dict[str, dict[str, float]]:
    """Recall@k per language and overall, plus MRR@10, for every method."""
    results: dict[str, dict[str, float]] = {}
    answerable = [q for q in questions if q.answerable]
    for method in METHODS:
        recalls: dict[str, list[float]] = {lang: [] for lang in retrievers_by_lang}
        ranks: list[float] = []
        for q in answerable:
            hits = retrievers_by_lang[q.lang][method].search(q.question, k=50)
            provisions = top_provisions(hits, k=10)
            recalls[q.lang].append(recall_at_k(provisions, q.relevant, k))
            ranks.append(reciprocal_rank(provisions, q.relevant))
        row = {lang: mean(values) for lang, values in recalls.items()}
        row["all"] = mean([v for values in recalls.values() for v in values])
        row["mrr"] = mean(ranks)
        results[method] = row
    return results


def format_table(results: dict[str, dict[str, float]], k: int, counts: dict[str, int]) -> str:
    """Markdown table, ready to paste into the README."""
    langs = [lang for lang in LANGUAGES if counts.get(lang)]
    header = " | ".join(f"Recall@{k} {lang.upper()} (n={counts[lang]})" for lang in langs)
    lines = [
        f"| Method | {header} | Recall@{k} all | MRR@10 |",
        "|---|" + "---|" * (len(langs) + 2),
    ]
    for method, row in results.items():
        cells = " | ".join(f"{row[lang]:.3f}" for lang in langs)
        lines.append(f"| {method} | {cells} | {row['all']:.3f} | {row['mrr']:.3f} |")
    return "\n".join(lines)


def make_embedder(name: str) -> Embedder:
    return HashingEmbedder() if name == "hashing" else FastEmbedEmbedder(name)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="copilot-retrieval")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument(
        "--embedder",
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        help='fastembed model name, or "hashing" for a fast non-semantic test embedder',
    )
    sub = parser.add_subparsers(dest="command", required=True)
    compare = sub.add_parser("compare", help="Recall@k of BM25, dense and hybrid")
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
    counts = {lang: sum(q.lang == lang and q.answerable for q in questions) for lang in langs}
    print(format_table(evaluate(retrievers, questions, args.k), args.k, counts))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
