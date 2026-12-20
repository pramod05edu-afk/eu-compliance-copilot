from pathlib import Path

from compliance_copilot.ingest.models import Kind
from compliance_copilot.ingest.parse import parse_document, read_jsonl, write_jsonl


def by_id(xhtml: bytes) -> dict[str, object]:
    return {p.id: p for p in parse_document(xhtml, "demo", "en")}


def test_finds_every_unit_and_ignores_other_divs(mini_xhtml: bytes) -> None:
    ids = [p.id for p in parse_document(mini_xhtml, "demo", "en")]

    assert ids == [
        "demo:art:1",
        "demo:art:2",
        "demo:art:10",
        "demo:rct:1",
        "demo:rct:2",
        "demo:anx:II",
        "demo:anx:IV",
    ]


def test_article_has_title_chapter_and_section(mini_xhtml: bytes) -> None:
    provisions = {p.id: p for p in parse_document(mini_xhtml, "demo", "en")}

    art1, art10 = provisions["demo:art:1"], provisions["demo:art:10"]
    assert art1.kind is Kind.ARTICLE
    assert art1.title == "Subject matter"  # whitespace collapsed
    assert (art1.chapter, art1.section) == ("I", None)
    assert (art10.chapter, art10.section) == ("II", "3")


def test_point_labels_are_joined_to_their_text(mini_xhtml: bytes) -> None:
    provisions = {p.id: p for p in parse_document(mini_xhtml, "demo", "en")}

    lines = provisions["demo:art:10"].text.split("\n")
    assert lines == [
        "Article 10",
        "Obligations",
        "1. Providers shall:",
        "(a) keep logs;",
        "(b) report incidents.",
    ]
    assert "— terrorism," in provisions["demo:anx:II"].text


def test_recital_number_is_removed_and_nbsp_normalised(mini_xhtml: bytes) -> None:
    provisions = {p.id: p for p in parse_document(mini_xhtml, "demo", "en")}

    assert provisions["demo:rct:1"].text == "First recital, with a non-breaking space."
    assert provisions["demo:rct:2"].title is None


def test_annex_title_is_the_second_heading(mini_xhtml: bytes) -> None:
    provisions = {p.id: p for p in parse_document(mini_xhtml, "demo", "en")}

    assert provisions["demo:anx:IV"].title == "Technical documentation"


def test_same_ids_in_every_language(mini_xhtml: bytes) -> None:
    english = [p.id for p in parse_document(mini_xhtml, "demo", "en")]
    german = [p.id for p in parse_document(mini_xhtml, "demo", "de")]

    assert english == german


def test_jsonl_round_trip(mini_xhtml: bytes, tmp_path: Path) -> None:
    provisions = parse_document(mini_xhtml, "demo", "en")
    path = tmp_path / "out" / "demo_en.jsonl"

    write_jsonl(provisions, path)

    assert read_jsonl(path) == provisions
    assert b"\r\n" not in path.read_bytes()
