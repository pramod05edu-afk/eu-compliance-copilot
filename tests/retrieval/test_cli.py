import json
from pathlib import Path

import pytest

from compliance_copilot.ingest.models import Provision
from compliance_copilot.ingest.parse import write_jsonl
from compliance_copilot.retrieval.cli import main


@pytest.fixture
def data_dir(tmp_path: Path, provisions: list[Provision]) -> Path:
    processed = tmp_path / "processed"
    processed.mkdir()
    for lang in ("en", "de"):
        localized = [p.model_copy(update={"lang": lang}) for p in provisions]
        write_jsonl(localized, processed / f"ai_act_{lang}.jsonl")
        write_jsonl([], processed / f"cra_{lang}.jsonl")
    questions = [
        {
            "id": "q1",
            "lang": "en",
            "question": "prohibited practices",
            "relevant": ["ai_act:art:5"],
        },
        {"id": "q2", "lang": "de", "question": "Fines penalties", "relevant": ["ai_act:art:99"]},
        {"id": "q3", "lang": "en", "question": "weather", "relevant": [], "answerable": False},
    ]
    (tmp_path / "dev.jsonl").write_text("\n".join(json.dumps(q) for q in questions), "utf-8")
    return tmp_path


def test_compare_prints_a_row_per_method(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--data-dir", str(data_dir), "--embedder", "hashing", "compare"]
    assert main([*args, "--questions", str(data_dir / "dev.jsonl")]) == 0
    out = capsys.readouterr().out
    assert "Recall@5 EN (n=1)" in out and "Recall@5 DE (n=1)" in out
    bm25_row = next(line for line in out.splitlines() if line.startswith("| bm25"))
    assert "| 1.000 | 1.000 | 1.000 | 1.000 |" in bm25_row
    assert "| dense" in out and "| hybrid" in out


def test_search_prints_ranked_hits(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--data-dir", str(data_dir), "--embedder", "hashing", "search", "penalties"]
    assert main([*args, "--method", "bm25", "--k", "1"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("1. [ai_act:art:99]")
