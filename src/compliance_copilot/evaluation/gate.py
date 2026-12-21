"""The eval gate: compare current metrics with a committed baseline.

The baseline is a reviewed, versioned file (data/eval/baseline.json). A change that makes
retrieval worse than baseline minus tolerance fails CI. A change that makes it better
should update the baseline in the same PR, so the bar only moves up, on purpose.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel


class Baseline(BaseModel):
    """What the gate compares against."""

    questions: str  # path of the question file, relative to the repo root
    method: str
    k: int
    metrics: dict[str, float]
    tolerance: dict[str, float]  # allowed drop per metric


@dataclass(frozen=True)
class Check:
    """One metric compared with the baseline."""

    metric: str
    baseline: float
    current: float
    tolerance: float

    @property
    def passed(self) -> bool:
        # round() avoids failing on float noise such as 0.8999999 vs 0.9
        return round(self.current, 6) >= round(self.baseline - self.tolerance, 6)

    @property
    def delta(self) -> float:
        return self.current - self.baseline


def load_baseline(path: Path) -> Baseline:
    return Baseline.model_validate_json(path.read_text(encoding="utf-8"))


def write_baseline(baseline: Baseline, path: Path) -> None:
    text = json.dumps(baseline.model_dump(), indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def compare(baseline: Baseline, current: dict[str, float]) -> list[Check]:
    """One check per gated metric. A metric missing from ``current`` counts as 0."""
    return [
        Check(metric, baseline.metrics[metric], current.get(metric, 0.0), tolerance)
        for metric, tolerance in sorted(baseline.tolerance.items())
    ]


def format_checks(checks: list[Check]) -> str:
    """Markdown table for the CI job summary."""
    lines = [
        "| Metric | Baseline | Current | Δ | Allowed drop | Result |",
        "|---|---|---|---|---|---|",
    ]
    for c in checks:
        result = "✅ pass" if c.passed else "❌ FAIL"
        lines.append(
            f"| {c.metric} | {c.baseline:.3f} | {c.current:.3f} | {c.delta:+.3f} "
            f"| {c.tolerance:.3f} | {result} |"
        )
    return "\n".join(lines)
