# Step 5b: An MCP server, so Claude can search the law with your tools

**Goal:** expose the corpus as two MCP tools that any MCP client (Claude Desktop, IDE agents,
MCP Inspector) can call.

**Time:** about 3 hours. **Branch:** `feat/mcp-server`. **Milestone:** M2 – Deployed copilot.

**Done when:** Claude Desktop shows the `eu-compliance-copilot` tools, you ask it a question,
and it calls `search_articles` and `get_article` and answers with the article text (take a
screenshot for the README and LinkedIn).

---

## 1. What MCP is (in one minute)

**MCP (Model Context Protocol)** is an open standard for connecting AI assistants to tools and
data. Think "USB-C for AI apps": write a server once, and every MCP client can use it.

```
Claude Desktop (MCP client)  <── JSON-RPC over stdio ──>  copilot-mcp (our MCP server)
  "Can HR read moods from faces?"                           search_articles("emotion recognition workplace")
  decides which tool to call  ─────────────────────────>    → [ai_act:art:5, ai_act:rct:44, …]
  reads the result            ─────────────────────────>    get_article("ai_act:art:5")
  writes the answer, cites Art. 5                           → full official text + EUR-Lex link
```

A server offers **tools** (functions the model can call), **resources** (data it can read) and
**prompts** (templates). We use tools only.

## 2. What we built

| File | What it does |
|------|--------------|
| `mcp_server/library.py` | `Library`: hybrid search grouped by provision + id → full text lookup. No MCP inside, easy to test |
| `mcp_server/server.py` | `build_server()`: the two tools with typed, validated inputs and structured outputs; `copilot-mcp` entry point |
| `pyproject.toml` | `mcp>=2.4` and the `copilot-mcp` command |
| `tests/mcp_server/test_server.py` | 9 tests through a real in-process MCP client (`mcp.Client(server)`) |
| `docs/adr/0009-mcp-server.md` | The decision record |

## 3. Concepts (interview depth)

### Our server has no LLM
The client's model (Claude) already reasons and writes well. Our job is the part it can't do:
find the right provision in 500+ articles and recitals, and return the **official text**. So the
server needs no LLM key and costs nothing per call. *Interview line:* "Put retrieval in the tool
and reasoning in the client."

### Tool design is prompt design
The model chooses tools by their **name, description and input schema**. So the descriptions say
what comes back ("ids, headings, snippet, EUR-Lex link"), the inputs are constrained
(`k` 1-10, `lang` en/de, an id **pattern** like `ai_act:art:50`), and the error for an unknown id
tells the model what to do next ("Use search_articles to find valid ids").

### Two small tools beat one big one
`search_articles` returns short snippets (cheap on the model's context window); `get_article`
returns the full text only for what the model decides to read. That's the same idea as our own
RAG context budget, now controlled by the client.

### Annotations and structured output
`readOnlyHint` tells the client the tool changes nothing, so it can run it without asking each
time. Returning Pydantic models gives the client JSON with a schema (`structuredContent`).

### stdio and logging
With the stdio transport, **stdout is the protocol**. One stray `print()` corrupts it. That's why
`main()` sends all logging to stderr.

### Lazy loading
The client starts the server when it launches. Loading the corpus and indexes takes a few
seconds, so it happens on the first tool call, not at startup.

### Testing an MCP server
`mcp.Client(build_server(lambda: fake_library))` connects in-process: real protocol, real
validation, no subprocess. A fake library keeps tests fast and offline.

## 4. Your steps

### 4.1 Branch and files
```powershell
git switch main
git pull
git switch -c feat/mcp-server
```
I copy the files into your folder. Then:
```powershell
uv sync
uv run pytest -q
uv run ruff check .
uv run mypy
```

### 4.2 Connect Claude Desktop
1. Find the full path of `uv`: `(Get-Command uv).Source`. Copy it.
2. Claude Desktop → **Settings → Developer → Edit Config**. It opens
   `claude_desktop_config.json`. Add this (keep any existing entries; use **double backslashes**):
   ```json
   {
     "mcpServers": {
       "eu-compliance-copilot": {
         "command": "C:\\Users\\<you>\\.local\\bin\\uv.exe",
         "args": ["run", "--directory", "D:\\AI projects\\eu-compliance-copilot", "copilot-mcp"]
       }
     }
   }
   ```
   `--directory` makes uv run inside the project, so it finds `data/` and your `.env`
   (the Jina key, for the dense half of the search; without it, search falls back to BM25).
3. **Quit Claude Desktop completely** (also from the system tray) and start it again.
4. In a new chat, the tools menu should list `search_articles` and `get_article`.
5. Ask: *"Using the EU compliance tools, can my HR software read employees' moods from their
   faces? Quote the article."* Allow the tool calls. Take a screenshot showing the tool calls
   and the answer.

If it doesn't show up: Settings → Developer shows the server's status and a log. Send me the log.

Optional, if you have Node.js: `npx @modelcontextprotocol/inspector uv run copilot-mcp` opens
the **MCP Inspector** in your browser, where you can call each tool by hand.

### 4.3 Commits
```powershell
git add src/compliance_copilot/mcp_server pyproject.toml uv.lock tests/mcp_server
git commit -m "feat(mcp): MCP server with search_articles and get_article"

git add README.md docs
git commit -m "docs: ADR 0009, step 5b guide and Claude Desktop setup"

git add src/compliance_copilot/__init__.py pyproject.toml uv.lock
git commit -m "chore: bump version to 0.2.0"

git status   # should be clean
git push -u origin feat/mcp-server
```
Open the PR, put the screenshot in it, check **Files changed**, wait for the 3 checks, merge.
Step 5 is done when this is merged. Then close the M2 milestone and release:
```powershell
git switch main
git pull
git tag -a v0.2.0 -m "v0.2.0: agent with retry + MCP server"
git push origin v0.2.0
```
**Releases → Draft a new release** → tag `v0.2.0` → **Generate release notes** → add the screenshot → Publish.

## 5. Interview questions

1. *What is MCP and why use it?* A standard protocol between AI clients and tools. One server works
   in Claude Desktop, IDEs and agent frameworks, instead of a custom plugin for each.
2. *Why doesn't your MCP server call an LLM?* The client already has one. The server does retrieval
   and returns source text, so it's cheap, deterministic, and the client can check the source.
3. *How do you design tools so the model uses them well?* Clear names and descriptions, constrained
   inputs (enums, ranges, patterns), small outputs first (search) and detail on demand (get), and
   error messages that say what to do next.
4. *What's the risk of exposing tools to a model?* Prompt injection through tool output and
   unwanted side effects. Ours are read-only, return official law text only, and validate inputs.
5. *stdio vs Streamable HTTP?* stdio: local, the client starts the process, no network or auth.
   HTTP: remote and shareable, but needs auth, rate limits and hosting. We chose stdio for now.
6. *How did you test it?* An in-process MCP client against the real server with a fake corpus:
   tool listing, schemas, validation errors, structured results, and the missing-corpus error.
