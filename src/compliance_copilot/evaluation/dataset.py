"""Labelled evaluation questions, stored as JSON Lines in data/eval/."""

from pathlib import Path

from pydantic import BaseModel, Field


class Question(BaseModel):
    """One evaluation question with the provision ids that answer it."""

    id: str
    lang: str
    question: str
    relevant: list[str] = Field(default_factory=list)  # e.g. ["ai_act:art:5"]
    answerable: bool = True


def load_questions(path: Path) -> list[Question]:
    """Read a JSONL file of questions."""
    with path.open(encoding="utf-8") as handle:
        return [Question.model_validate_json(line) for line in handle if line.strip()]
