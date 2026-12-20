from compliance_copilot.ingest.models import Kind
from compliance_copilot.retrieval.chunking import chunk_provision, heading_for

from .conftest import provision


def test_heading_names_regulation_kind_number_and_title() -> None:
    p = provision("5", "Prohibited AI practices", "x")
    assert heading_for(p) == "AI Act Article 5 – Prohibited AI practices"


def test_heading_without_title() -> None:
    p = provision("1", "", "x", Kind.RECITAL)
    assert heading_for(p) == "AI Act Recital 1"


def test_heading_in_german() -> None:
    p = provision("5", "Verbotene Praktiken", "x").model_copy(update={"lang": "de"})
    assert heading_for(p) == "KI-Verordnung Artikel 5 – Verbotene Praktiken"


def test_short_provision_is_one_chunk() -> None:
    chunks = chunk_provision(provision("5", "T", "one line\nsecond line"))
    assert [c.id for c in chunks] == ["ai_act:art:5#0"]
    assert chunks[0].search_text.startswith("AI Act Article 5 – T\n")


def test_long_provision_is_split_on_paragraphs_within_limit() -> None:
    text = "\n".join(f"Paragraph {i} " + "word " * 30 for i in range(10))
    chunks = chunk_provision(provision("5", "T", text), max_chars=400)
    assert len(chunks) > 1
    assert all(len(c.text) <= 400 for c in chunks)
    assert all(c.provision_id == "ai_act:art:5" for c in chunks)
    assert "\n".join(c.text for c in chunks).count("Paragraph") == 10


def test_single_overlong_line_is_split_by_words() -> None:
    chunks = chunk_provision(provision("5", "T", "word " * 400), max_chars=300)
    assert len(chunks) > 1
    assert all(len(c.text) <= 300 for c in chunks)
