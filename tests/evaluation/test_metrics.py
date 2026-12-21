import pytest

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
