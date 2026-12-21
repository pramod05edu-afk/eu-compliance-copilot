import json
from pathlib import Path

import pytest

from compliance_copilot.ingest.models import Kind, Provision
from compliance_copilot.ingest.parse import write_jsonl


def _provision(number: str, title: str, text: str, kind: Kind = Kind.ARTICLE) -> Provision:
    return Provision(
        id=f"ai_act:{kind.value}:{number}",
        regulation="ai_act",
        lang="en",
        kind=kind,
        number=number,
        title=title,
        chapter=None,
        section=None,
        text=text,
    )


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A tiny corpus in both languages plus a golden file, laid out like the real repo."""
    provisions = [
        _provision(
            "5", "Prohibited AI practices", "The following AI practices shall be prohibited."
        ),
        _provision("99", "Penalties", "Fines of up to EUR 35 000 000 shall apply."),
        _provision("1", "", "Recital about innovation and trustworthy AI.", Kind.RECITAL),
    ]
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
        {"id": "q2", "lang": "de", "question": "fines penalties", "relevant": ["ai_act:art:99"]},
        {"id": "q3", "lang": "en", "question": "zebra", "relevant": ["ai_act:art:42"]},
        {"id": "q4", "lang": "en", "question": "weather", "relevant": [], "answerable": False},
    ]
    lines = "\n".join(json.dumps(q) for q in questions)
    (tmp_path / "golden.jsonl").write_text(lines, encoding="utf-8")
    return tmp_path
