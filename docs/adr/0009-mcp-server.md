# ADR 0009: Expose the corpus as an MCP server (read-only tools, stdio)

- Status: accepted
- Date: 2026-12-29

## Context

The copilot answers questions through its own web page. Many users already work inside an AI
assistant (Claude Desktop, IDE agents). The Model Context Protocol (MCP) is the standard way to
give such assistants tools. Job ads for AI engineers increasingly list MCP next to RAG and agents.

## Decision

A small MCP server, `copilot-mcp`, built with the official Python SDK (`mcp` 2.x, `MCPServer`):

| Tool | Input | Output |
|---|---|---|
| `search_articles` | `query` (3-500 chars), `lang` en/de, optional `regulation` ai_act/cra, `k` 1-10 | ids, headings, a 300-char snippet, EUR-Lex link |
| `get_article` | `provision_id` (validated pattern, e.g. `ai_act:art:50`), `lang` | full official text, title, link |

- **Retrieval only, no LLM.** The client's model does the reasoning; we supply the law. No LLM key,
  no LLM cost, and the client can read the full text instead of trusting our summary.
- **Read-only annotations** (`readOnlyHint`, `idempotentHint`), so clients can call the tools
  without asking for confirmation every time.
- **Structured output** (Pydantic models), so clients get JSON with a schema, not just text.
- **stdio transport**, run locally next to the corpus. The corpus loads on the first tool call,
  so the server starts instantly.
- Same hybrid retriever as the API, same BM25 fallback when the embedding API is unavailable.

## Alternatives considered

- **Remote MCP over Streamable HTTP on the Render URL:** anyone could add it as a connector, which
  is a strong demo. Rejected for now: it needs auth or tight rate limits to protect the free Jina
  quota, and Render's 0.1 CPU is shared with the web app. Possible later step.
- **An `ask` tool that returns our generated answer:** duplicates what the client model does better,
  and spends our free Groq quota. Rejected.
- **MCP resources (one per article):** 500+ resources clutter the client UI; a lookup tool is simpler.

## Consequences

- The `mcp` package and its dependencies are now in the main dependency set (the API does not
  import them, so runtime memory is unchanged; the image is slightly larger).
- Users need the corpus locally (`copilot-ingest all`) to run the server.
