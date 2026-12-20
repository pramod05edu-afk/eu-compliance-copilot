import pytest

from compliance_copilot.ingest.models import Kind, Provision
from compliance_copilot.retrieval.chunking import Chunk, chunk_all


def provision(number: str, title: str, text: str, kind: Kind = Kind.ARTICLE) -> Provision:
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
def provisions() -> list[Provision]:
    return [
        provision(
            "5", "Prohibited AI practices", "The following AI practices shall be prohibited."
        ),
        provision(
            "6", "Classification rules for high-risk AI systems", "An AI system is high-risk."
        ),
        provision("99", "Penalties", "Fines of up to EUR 35 000 000 shall apply."),
        provision("1", "", "Recital about innovation and trustworthy AI.", Kind.RECITAL),
    ]


@pytest.fixture
def chunks(provisions: list[Provision]) -> list[Chunk]:
    return chunk_all(provisions)
