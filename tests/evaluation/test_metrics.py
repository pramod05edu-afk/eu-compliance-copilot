from pathlib import Path

import pytest

from compliance_copilot.evaluation.dataset import load_questions
from compliance_copilot.evaluation.metrics import mean, recall_at_k, reciprocal_rank


def test_recall_at_k() -> None:
    assert recall_at_k(["a", "b", "c"], ["c", "z"], k=3) == 0.5
    assert recall_at_k(["a", "b", "c"], ["c"], k=2) == 0.0


def test_recall_needs_relevant_items() -> None:
    with pytest.raises(ValueError):
        recall_at_k(["a"], [], k=1)


def test_reciprocal_rank() -> None:
    assert reciprocal_rank(["a", "b", "c"], ["b"]) == 0.5
    assert reciprocal_rank(["a"], ["z"]) == 0.0


def test_mean() -> None:
    assert mean([1.0, 0.0]) == 0.5
    assert mean([]) == 0.0


def test_dev_set_is_valid() -> None:
    questions = load_questions(Path("data/eval/dev.jsonl"))
    assert len({q.id for q in questions}) == len(questions)
    assert {q.lang for q in questions} == {"en", "de"}
    assert all(q.relevant for q in questions if q.answerable)
