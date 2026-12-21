from compliance_copilot.evaluation.dataset import Question
from compliance_copilot.evaluation.harness import (
    MethodResult,
    Miss,
    counts,
    format_misses,
    format_table,
)


def test_counts_skip_unanswerable() -> None:
    questions = [
        Question(id="a", lang="en", question="x", relevant=["r"]),
        Question(id="b", lang="de", question="x", relevant=["r"]),
        Question(id="c", lang="en", question="x", answerable=False),
    ]
    assert counts(questions) == {"de": 1, "en": 1}


def test_metrics_are_flattened_for_the_gate() -> None:
    result = MethodResult(recall={"en": 1.0, "all": 0.5}, mrr=0.25)
    assert result.metrics() == {"recall_en": 1.0, "recall_all": 0.5, "mrr": 0.25}


def test_format_table_and_misses() -> None:
    q = Question(id="q1", lang="en", question="Why?", relevant=["ai_act:art:5"])
    result = MethodResult(recall={"en": 0.0, "all": 0.0}, mrr=0.0, misses=[Miss(q, [])])
    table = format_table({"bm25": result}, 5, {"en": 1})
    assert "| bm25 | 0.000 | 0.000 | 0.000 |" in table
    assert "`q1` Why?" in format_misses(result)
    assert "got nothing" in format_misses(result)
    assert format_misses(MethodResult(recall={"all": 1.0}, mrr=1.0)) == "No misses."
