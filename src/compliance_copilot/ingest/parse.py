"""Split an Official Journal XHTML document into articles, recitals and annexes.

The Publications Office marks every citable unit with a stable id:
``art_5`` (Article 5), ``rct_12`` (Recital 12), ``anx_III`` (Annex III).
Articles sit inside chapter/section containers such as ``cpt_III.sct_1``.
"""

import re
from pathlib import Path

from lxml import etree

from compliance_copilot.ingest.models import Kind, Provision

_LABEL = re.compile(r"^(\(\w{1,4}\)|\d{1,3}\.|[ivx]{1,5}\)|—|-)$")
_UNIT_ID = re.compile(r"^(art|rct|anx)_([0-9]+|[IVXL]+)$")
_SPACES = re.compile(r"\s+")


def _clean(text: str) -> str:
    """Collapse all whitespace (including non-breaking spaces) to single spaces."""
    return _SPACES.sub(" ", text.replace("\u00a0", " ")).strip()


def _text(element: etree._Element) -> str:
    """All text inside an element, whitespace-normalised."""
    return _clean("".join(str(part) for part in element.itertext()))


def _paragraph_lines(element: etree._Element) -> list[str]:
    """Text of every <p> under ``element``, in order, with list labels joined to their text.

    The Journal lays out points as two table cells: "(a)" and the text. We merge
    such label-only lines with the next line so a point reads "(a) the placing ...".
    """
    lines = [_text(p) for p in element.iter("{*}p")]
    lines = [line for line in lines if line]
    merged: list[str] = []
    pending_label = ""
    for line in lines:
        if _LABEL.match(line):
            pending_label = f"{pending_label} {line}".strip()
            continue
        merged.append(f"{pending_label} {line}".strip() if pending_label else line)
        pending_label = ""
    if pending_label:
        merged.append(pending_label)
    return merged


def _chapter_and_section(element: etree._Element) -> tuple[str | None, str | None]:
    """Find the enclosing chapter (and section) from ancestor ids like ``cpt_III.sct_1``."""
    for ancestor in element.iterancestors():
        ancestor_id = ancestor.get("id", "")
        if ancestor_id.startswith("cpt_"):
            match = re.match(r"^cpt_([IVXL]+)(?:\.sct_(\d+))?$", ancestor_id)
            if match:
                return match.group(1), match.group(2)
    return None, None


def _children_with_class(element: etree._Element, css_class: str) -> list[etree._Element]:
    """Direct children whose class attribute contains ``css_class``."""
    return [child for child in element if css_class in (child.get("class") or "").split()]


def parse_document(xhtml: bytes, regulation: str, lang: str) -> list[Provision]:
    """Parse one XHTML document into provisions, sorted articles → recitals → annexes."""
    parser = etree.XMLParser(recover=True, resolve_entities=False, no_network=True)
    root = etree.fromstring(xhtml, parser=parser)
    provisions: list[Provision] = []

    for element in root.iter("{*}div"):
        match = _UNIT_ID.match(element.get("id", ""))
        if not match:
            continue
        kind, number = Kind(match.group(1)), match.group(2)
        lines = _paragraph_lines(element)
        title: str | None = None
        chapter = section = None

        if kind is Kind.ARTICLE:
            titles = _children_with_class(element, "eli-title")
            title = _text(titles[0]) if titles else None
            chapter, section = _chapter_and_section(element)
        elif kind is Kind.RECITAL:
            # First line is the recital's own number "(12)": drop it from the text.
            if lines and lines[0].startswith(f"({number})"):
                lines[0] = lines[0][len(number) + 2 :].strip()
        elif kind is Kind.ANNEX:
            headings = _children_with_class(element, "oj-doc-ti")
            if len(headings) > 1:
                title = _text(headings[1])

        provisions.append(
            Provision(
                id=f"{regulation}:{kind.value}:{number}",
                regulation=regulation,
                lang=lang,
                kind=kind,
                number=number,
                title=title,
                chapter=chapter,
                section=section,
                text="\n".join(line for line in lines if line),
            )
        )

    order = {Kind.ARTICLE: 0, Kind.RECITAL: 1, Kind.ANNEX: 2}
    provisions.sort(key=lambda p: (order[p.kind], _sort_number(p.number)))
    return provisions


_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50}


def _sort_number(number: str) -> int:
    if number.isdigit():
        return int(number)
    values = [_ROMAN[c] for c in number]
    return sum(-v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values))


def write_jsonl(provisions: list[Provision], path: Path) -> None:
    """Write provisions as JSON Lines (one provision per line), UTF-8, LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for provision in provisions:
            handle.write(provision.model_dump_json() + "\n")


def read_jsonl(path: Path) -> list[Provision]:
    """Read provisions written by :func:`write_jsonl`."""
    with path.open(encoding="utf-8") as handle:
        return [Provision.model_validate_json(line) for line in handle if line.strip()]
