"""Split provisions into retrieval chunks that stay citable.

Each chunk keeps the id of the provision it came from, so every search hit can be
cited as e.g. ``ai_act:art:5``. A short heading ("AI Act Article 5 – Prohibited AI
practices") is prepended to every chunk so a chunk from the middle of a long article
still says where it comes from.
"""

import re

from pydantic import BaseModel

from compliance_copilot.ingest.models import Kind, Provision

DEFAULT_MAX_CHARS = 700

REGULATION_NAMES = {
    "en": {"ai_act": "AI Act", "cra": "Cyber Resilience Act"},
    "de": {"ai_act": "KI-Verordnung", "cra": "Cyberresilienzverordnung"},
}
KIND_NAMES = {
    "en": {Kind.ARTICLE: "Article", Kind.RECITAL: "Recital", Kind.ANNEX: "Annex"},
    "de": {Kind.ARTICLE: "Artikel", Kind.RECITAL: "Erwägungsgrund", Kind.ANNEX: "Anhang"},
}
_SENTENCE_END = re.compile(r"(?<=[.;:])\s+")


class Chunk(BaseModel):
    """A piece of one provision, sized for retrieval."""

    id: str  # e.g. "ai_act:art:5#2"
    provision_id: str  # e.g. "ai_act:art:5"
    lang: str
    heading: str
    text: str

    @property
    def search_text(self) -> str:
        """What gets indexed: the heading plus the chunk body."""
        return f"{self.heading}\n{self.text}"

    @property
    def kind(self) -> str:
        """Provision kind taken from the id: "art", "rct" or "anx"."""
        return self.provision_id.split(":")[1]


def heading_for(provision: Provision) -> str:
    """Human-readable label, e.g. 'AI Act Article 5 – Prohibited AI practices'."""
    regulation = REGULATION_NAMES[provision.lang].get(provision.regulation, provision.regulation)
    kind = KIND_NAMES[provision.lang][provision.kind]
    label = f"{regulation} {kind} {provision.number}"
    return f"{label} – {provision.title}" if provision.title else label


def _split_long_line(line: str, max_chars: int) -> list[str]:
    """Split a single over-long paragraph at sentence ends, then hard-wrap if needed."""
    pieces: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(line):
        while len(sentence) > max_chars:
            pieces.append(sentence[:max_chars])
            sentence = sentence[max_chars:]
        if current and len(current) + 1 + len(sentence) > max_chars:
            pieces.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        pieces.append(current)
    return pieces


def chunk_provision(provision: Provision, max_chars: int = DEFAULT_MAX_CHARS) -> list[Chunk]:
    """Greedily pack whole paragraphs into chunks of at most ``max_chars`` characters."""
    lines: list[str] = []
    for line in provision.text.split("\n"):
        lines.extend(_split_long_line(line, max_chars) if len(line) > max_chars else [line])

    bodies: list[str] = []
    current: list[str] = []
    for line in lines:
        if current and len("\n".join([*current, line])) > max_chars:
            bodies.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        bodies.append("\n".join(current))

    heading = heading_for(provision)
    return [
        Chunk(
            id=f"{provision.id}#{index}",
            provision_id=provision.id,
            lang=provision.lang,
            heading=heading,
            text=body,
        )
        for index, body in enumerate(bodies)
    ]


def chunk_all(provisions: list[Provision], max_chars: int = DEFAULT_MAX_CHARS) -> list[Chunk]:
    """Chunk every provision, keeping document order."""
    return [chunk for p in provisions for chunk in chunk_provision(p, max_chars)]
