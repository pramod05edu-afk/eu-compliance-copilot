"""Which regulations and languages make up the corpus."""

from dataclasses import dataclass

CELLAR_BASE = "https://publications.europa.eu/resource/celex/"

# Our short language codes -> the ISO 639-2 codes the Cellar API expects.
LANGUAGES: dict[str, str] = {"en": "eng", "de": "deu"}


@dataclass(frozen=True)
class Regulation:
    """One legal act in the corpus."""

    key: str  # short id used in file names and provision ids, e.g. "ai_act"
    celex: str  # official EU document number, e.g. "32024R1689"
    name: str


REGULATIONS: tuple[Regulation, ...] = (
    Regulation(key="ai_act", celex="32024R1689", name="Artificial Intelligence Act"),
    Regulation(key="cra", celex="32024R2847", name="Cyber Resilience Act"),
)


def get_regulation(key: str) -> Regulation:
    """Look up a regulation by its short key."""
    for regulation in REGULATIONS:
        if regulation.key == key:
            return regulation
    raise KeyError(f"Unknown regulation: {key!r}")
