"""The MCP server: two read-only tools over the AI Act and the Cyber Resilience Act.

Claude (or any MCP client) does the reasoning and writing; our server does what it is good
at: finding the right provisions and returning the official text with a citation link.
No LLM key is needed. Run it with ``copilot-mcp`` (stdio transport).
"""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from compliance_copilot import __version__
from compliance_copilot.mcp_server.library import (
    CorpusMissingError,
    Library,
    ProvisionText,
    SearchResult,
    UnknownProvisionError,
    get_library,
)

INSTRUCTIONS = """\
Search and read two EU laws: the AI Act (Regulation (EU) 2024/1689, ids "ai_act:...") and the
Cyber Resilience Act (Regulation (EU) 2024/2847, ids "cra:..."), in English or German.
Use search_articles to find relevant provisions, then get_article to read the full text before
you answer. Cite provisions by id and link the EUR-Lex url. This is not legal advice.
"""
PROVISION_ID = r"^(ai_act|cra):(art|rct|anx):[0-9A-Za-z]{1,6}$"
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False, idempotent_hint=True)

Lang = Annotated[Literal["en", "de"], Field(description="Language of the text: en or de.")]


def build_server(library: Callable[[], Library] = get_library) -> MCPServer:
    """``library`` is called on the first tool call, so the server starts instantly."""

    def load() -> Library:
        try:
            return library()
        except CorpusMissingError as exc:
            raise ToolError(str(exc)) from None

    server = MCPServer(
        name="eu-compliance-copilot",
        title="EU Compliance Copilot",
        instructions=INSTRUCTIONS,
        version=__version__,
        website_url="https://github.com/pramod05edu-afk/eu-compliance-copilot",
    )

    @server.tool(title="Search the AI Act and CRA", annotations=READ_ONLY)
    def search_articles(
        query: Annotated[
            str,
            Field(
                min_length=3,
                max_length=500,
                description="What to look for, in plain words or legal terms.",
            ),
        ],
        lang: Lang = "en",
        regulation: Annotated[
            Literal["ai_act", "cra"] | None,
            Field(description="Only search one law: ai_act or cra. Default: both."),
        ] = None,
        k: Annotated[int, Field(ge=1, le=10, description="How many provisions.")] = 5,
    ) -> list[SearchResult]:
        """Find the articles, recitals and annexes that best match a query (hybrid BM25 +
        embedding search). Returns ids, headings, a short snippet and the EUR-Lex link."""
        return load().search(query, lang=lang, regulation=regulation, k=k)

    @server.tool(title="Read one provision", annotations=READ_ONLY)
    def get_article(
        provision_id: Annotated[
            str,
            Field(
                pattern=PROVISION_ID,
                description='Provision id, e.g. "ai_act:art:50", "cra:art:13", "ai_act:anx:III".',
            ),
        ],
        lang: Lang = "en",
    ) -> ProvisionText:
        """Return the full official text of one article, recital or annex."""
        try:
            return load().get(provision_id, lang)
        except UnknownProvisionError:
            raise ToolError(
                f"No provision {provision_id!r}. Use search_articles to find valid ids."
            ) from None

    return server


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="copilot-mcp", description="Serve the AI Act and CRA as MCP tools over stdio."
    )
    parser.parse_args(argv)
    # stdout carries the MCP protocol, so all logging must go to stderr.
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    build_server().run("stdio")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
