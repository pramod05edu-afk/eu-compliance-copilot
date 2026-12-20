"""Checks on the real corpus. Runs in CI after `copilot-ingest`; skipped if the data is absent."""

from pathlib import Path

import pytest

from compliance_copilot.ingest.parse import read_jsonl
from compliance_copilot.ingest.sources import LANGUAGES

PROCESSED = Path("data/processed")

# Official structure of the two regulations (articles, recitals, annexes).
EXPECTED = {
    "ai_act": {"art": 113, "rct": 180, "anx": 13},
    "cra": {"art": 71, "rct": 130, "anx": 8},
}

pytestmark = pytest.mark.skipif(
    not PROCESSED.exists(), reason="corpus not downloaded; run `uv run copilot-ingest all`"
)


@pytest.mark.parametrize("regulation", sorted(EXPECTED))
@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_provision_counts(regulation: str, lang: str) -> None:
    provisions = read_jsonl(PROCESSED / f"{regulation}_{lang}.jsonl")
    counts = {kind: sum(p.kind.value == kind for p in provisions) for kind in EXPECTED[regulation]}

    assert counts == EXPECTED[regulation]


@pytest.mark.parametrize("regulation", sorted(EXPECTED))
def test_every_provision_exists_in_both_languages(regulation: str) -> None:
    ids = {
        lang: [p.id for p in read_jsonl(PROCESSED / f"{regulation}_{lang}.jsonl")]
        for lang in LANGUAGES
    }

    assert ids["en"] == ids["de"]


@pytest.mark.parametrize("regulation", sorted(EXPECTED))
def test_no_empty_provisions(regulation: str) -> None:
    for lang in LANGUAGES:
        for provision in read_jsonl(PROCESSED / f"{regulation}_{lang}.jsonl"):
            assert len(provision.text) > 20, provision.id
            if provision.kind.value == "art":
                assert provision.title and provision.chapter, provision.id
