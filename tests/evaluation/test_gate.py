from pathlib import Path

from compliance_copilot.evaluation.gate import (
    Baseline,
    Check,
    compare,
    format_checks,
    load_baseline,
    write_baseline,
)


def make_baseline() -> Baseline:
    return Baseline(
        questions="data/eval/golden.jsonl",
        method="hybrid",
        k=5,
        metrics={"recall_all": 0.9, "mrr": 0.8},
        tolerance={"recall_all": 0.02, "mrr": 0.02},
    )


def test_small_drop_within_tolerance_passes() -> None:
    checks = compare(make_baseline(), {"recall_all": 0.88, "mrr": 0.85})
    assert all(c.passed for c in checks)


def test_drop_beyond_tolerance_fails() -> None:
    checks = {c.metric: c for c in compare(make_baseline(), {"recall_all": 0.85, "mrr": 0.8})}
    assert not checks["recall_all"].passed
    assert checks["mrr"].passed
    assert checks["recall_all"].delta < 0


def test_missing_metric_counts_as_zero() -> None:
    checks = compare(make_baseline(), {"mrr": 0.8})
    assert not next(c for c in checks if c.metric == "recall_all").passed


def test_float_noise_does_not_fail() -> None:
    assert Check("m", baseline=0.9, current=0.8799999999, tolerance=0.02).passed


def test_format_checks_marks_failures() -> None:
    table = format_checks(compare(make_baseline(), {"recall_all": 0.5, "mrr": 0.8}))
    assert "❌ FAIL" in table and "✅ pass" in table


def test_baseline_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "baseline.json"
    write_baseline(make_baseline(), path)
    assert load_baseline(path) == make_baseline()
    assert path.read_bytes().endswith(b"}\n")
