import json
from pathlib import Path

import pytest

from compliance_copilot.evaluation.cli import main


def run(data_dir: Path, *args: str) -> int:
    common = ["--data-dir", str(data_dir), "--embedder", "hashing"]
    return main([*common, "--baseline", str(data_dir / "baseline.json"), *args])


def test_report_prints_table_and_misses(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(data_dir, "report", "--questions", str(data_dir / "golden.jsonl")) == 0
    out = capsys.readouterr().out
    assert "| hybrid |" in out and "| rrf |" in out
    assert "1 unanswerable" in out
    assert "`q3` zebra" in out  # its label is not in the tiny corpus, so it is always a miss


def test_baseline_then_gate_passes(
    data_dir: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    golden = str(data_dir / "golden.jsonl")
    assert run(data_dir, "baseline", "--questions", golden) == 0
    baseline = json.loads((data_dir / "baseline.json").read_text("utf-8"))
    assert baseline["method"] == "hybrid" and "recall_all" in baseline["metrics"]

    summary = data_dir / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert run(data_dir, "gate") == 0
    assert "Eval gate (hybrid, Recall@5): passed" in summary.read_text("utf-8")


def test_gate_fails_on_regression(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    golden = str(data_dir / "golden.jsonl")
    assert run(data_dir, "baseline", "--questions", golden) == 0
    path = data_dir / "baseline.json"
    baseline = json.loads(path.read_text("utf-8"))
    baseline["metrics"] = {name: 1.0 for name in baseline["metrics"]}  # an impossible bar
    path.write_text(json.dumps(baseline), "utf-8")

    assert run(data_dir, "gate") == 1
    out = capsys.readouterr().out
    assert "FAILED" in out and "### Misses" in out
