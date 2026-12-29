from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from compliance_copilot.config import Settings
from compliance_copilot.ingest.models import Kind, Provision
from compliance_copilot.ingest.parse import write_jsonl
from compliance_copilot.mcp_server import library as library_module
from compliance_copilot.mcp_server import server as server_module
from compliance_copilot.mcp_server.library import (
    SNIPPET_CHARS,
    CorpusMissingError,
    Library,
    get_library,
    load_provisions,
)
from compliance_copilot.mcp_server.server import build_server

from ..answer.conftest import StaticRetriever, chunk

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def provision(provision_id: str, lang: str = "en", title: str | None = "Title") -> Provision:
    regulation, kind, number = provision_id.split(":")
    return Provision(
        id=provision_id,
        regulation=regulation,
        lang=lang,
        kind=Kind(kind),
        number=number,
        title=title,
        text=f"Full text of {provision_id} in {lang}.",
    )


@pytest.fixture
def library() -> Library:
    ranked = [
        chunk("ai_act:art:5", "Emotion recognition in the workplace is prohibited. " * 20),
        chunk("ai_act:art:5", "second chunk of the same article", index=1),
        chunk("ai_act:rct:44", "Concerns about emotion recognition."),
        chunk("cra:art:13", "Manufacturers shall handle vulnerabilities."),
    ]
    retriever = StaticRetriever(ranked)
    ids = ["ai_act:art:5", "ai_act:anx:III", "cra:art:13", "ai_act:rct:44"]
    return Library(
        retrievers={"en": retriever, "de": retriever},
        provisions={
            "en": {i: provision(i) for i in ids},
            "de": {i: provision(i, "de", title=None) for i in ids},
        },
    )


async def call(library: Library, tool: str, args: dict[str, Any]) -> Any:
    async with Client(build_server(lambda: library)) as client:
        return await client.call_tool(tool, args)


async def test_lists_two_read_only_tools(library: Library) -> None:
    async with Client(build_server(lambda: library)) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    assert set(tools) == {"search_articles", "get_article"}
    for tool in tools.values():
        assert tool.annotations is not None and tool.annotations.read_only_hint
        assert tool.output_schema  # structured results
    assert tools["search_articles"].input_schema["properties"]["k"]["maximum"] == 10


async def test_search_returns_distinct_provisions_with_links(library: Library) -> None:
    result = await call(library, "search_articles", {"query": "emotion recognition", "k": 5})
    assert not result.is_error
    hits = result.structured_content["result"]
    assert [h["id"] for h in hits] == ["ai_act:art:5", "ai_act:rct:44", "cra:art:13"]
    assert hits[0]["url"].endswith("CELEX:32024R1689#art_5")
    assert len(hits[0]["snippet"]) == SNIPPET_CHARS and hits[0]["snippet"].endswith("…")


async def test_search_one_regulation_and_k(library: Library) -> None:
    result = await call(
        library, "search_articles", {"query": "duties", "regulation": "cra", "lang": "de"}
    )
    hits = result.structured_content["result"]
    assert [h["id"] for h in hits] == ["cra:art:13"]
    assert "/DE/" in hits[0]["url"]
    one = await call(library, "search_articles", {"query": "emotion", "k": 1})
    assert len(one.structured_content["result"]) == 1


async def test_search_validates_arguments(library: Library) -> None:
    for args in ({"query": "x"}, {"query": "emotion", "k": 50}, {"query": "q?", "lang": "fr"}):
        assert (await call(library, "search_articles", args)).is_error


async def test_get_article_full_text(library: Library) -> None:
    result = await call(library, "get_article", {"provision_id": "ai_act:art:5"})
    article = result.structured_content
    assert article["text"] == "Full text of ai_act:art:5 in en."
    assert article["heading"] == "AI Act Article 5 – Title"
    assert article["kind"] == "art" and article["number"] == "5"
    german = await call(library, "get_article", {"provision_id": "ai_act:anx:III", "lang": "de"})
    assert german.structured_content["heading"] == "KI-Verordnung Anhang III"
    recital = await call(library, "get_article", {"provision_id": "ai_act:rct:44", "lang": "de"})
    assert recital.structured_content["heading"].startswith("KI-Verordnung Erwägungsgrund")


async def test_get_article_errors_are_helpful(library: Library) -> None:
    unknown = await call(library, "get_article", {"provision_id": "ai_act:art:999"})
    assert unknown.is_error and "search_articles" in unknown.content[0].text
    invalid = await call(library, "get_article", {"provision_id": "gdpr:art:83"})
    assert invalid.is_error


async def test_missing_corpus_says_how_to_fix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(library_module, "get_settings", lambda: Settings(data_dir=tmp_path))
    get_library.cache_clear()
    with pytest.raises(CorpusMissingError):
        get_library()
    async with Client(build_server()) as client:
        result = await client.call_tool("search_articles", {"query": "anything"})
    assert result.is_error and "copilot-ingest" in result.content[0].text
    get_library.cache_clear()


def test_get_library_loads_corpus(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    processed.mkdir()
    for regulation in ("ai_act", "cra"):
        for lang in ("en", "de"):
            write_jsonl(
                [provision(f"{regulation}:art:1", lang)], processed / f"{regulation}_{lang}.jsonl"
            )
    settings = Settings(data_dir=tmp_path, embedding_model="hashing")
    monkeypatch.setattr(library_module, "get_settings", lambda: settings)
    get_library.cache_clear()
    lib = get_library()
    assert set(lib.provisions["de"]) == {"ai_act:art:1", "cra:art:1"}
    assert lib.search("Full text", lang="en", k=2)
    assert load_provisions(tmp_path, "en")["cra:art:1"].lang == "en"
    get_library.cache_clear()


def test_main_runs_stdio(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class FakeServer:
        def run(self, transport: str) -> None:
            calls.append(transport)

    monkeypatch.setattr(server_module, "build_server", lambda: FakeServer())
    assert server_module.main([]) == 0
    assert calls == ["stdio"]
