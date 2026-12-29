"""``copilot-ask "question"``: the full answer pipeline from the terminal (needs LLM_API_KEY)."""

import argparse
import json
from collections.abc import Sequence

from fastapi import HTTPException

from compliance_copilot.api.main import get_service


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="copilot-ask")
    parser.add_argument("question")
    parser.add_argument("--lang", choices=["en", "de"], default=None)
    parser.add_argument("--json", action="store_true", help="print the raw API response")
    args = parser.parse_args(argv)
    try:
        service = get_service()
    except HTTPException as exc:
        print(f"Error: {exc.detail}")
        return 2
    answer = service.answer(args.question, args.lang)
    if args.json:
        print(json.dumps(answer.model_dump(), indent=2, ensure_ascii=False))
        return 0
    print(answer.answer)
    for citation in answer.citations:
        print(f"  - {citation.label}  {citation.url}")
    status = f"refused ({answer.refusal_reason})" if answer.refused else "answered"
    if answer.rewritten_query:
        print(f"\n(searched again as: {answer.rewritten_query})")
    steps = f" · {' > '.join(answer.steps)}" if answer.steps else ""
    print(f"\n[{status} · {answer.model} · {answer.latency_ms} ms{steps}]")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
