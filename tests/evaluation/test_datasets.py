"""The committed question files must stay valid, balanced and consistent with the corpus ids."""

import json
import re
from pathlib import Path

from compliance_copilot.evaluation.dataset import load_questions
from compliance_copilot.evaluation.gate import load_baseline

ID_PATTERN = re.compile(r"^(ai_act|cra):(art:\d+|rct:\d+|anx:[IVX]+)$")


def test_golden_set_has_the_planned_shape() -> None:
    questions = load_questions(Path("data/eval/golden.jsonl"))
    assert len(questions) == 80
    assert sum(q.lang == "en" for q in questions) == 60
    assert sum(q.lang == "de" for q in questions) == 20
    assert sum(not q.answerable for q in questions) == 10
    assert len({q.id for q in questions}) == 80


def test_labels_look_like_provision_ids() -> None:
    for name in ("dev", "golden"):
        for q in load_questions(Path(f"data/eval/{name}.jsonl")):
            assert all(ID_PATTERN.match(label) for label in q.relevant), q.id
            assert bool(q.relevant) == q.answerable, q.id


def test_golden_and_dev_do_not_overlap() -> None:
    dev = {q.question for q in load_questions(Path("data/eval/dev.jsonl"))}
    golden = {q.question for q in load_questions(Path("data/eval/golden.jsonl"))}
    assert not dev & golden


def test_committed_baseline_points_at_the_golden_set() -> None:
    baseline = load_baseline(Path("data/eval/baseline.json"))
    assert baseline.questions == "data/eval/golden.jsonl"
    assert set(baseline.tolerance) <= set(baseline.metrics)
    assert json.loads(Path("data/eval/baseline.json").read_text("utf-8"))["method"] == "hybrid"
