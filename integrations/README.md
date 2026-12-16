# Integrations: let any agent use skillab-hub

Three doors into the same core, pick whichever your agent speaks:

| Door | Start it | Good for |
|---|---|---|
| MCP (stdio) | `skillab-hub mcp` | Claude Desktop/Code, Cursor, Codex, Gemini CLI, Windsurf, Cline, Continue |
| MCP (streamable HTTP) | `skillab-hub serve` then `http://127.0.0.1:8765/mcp` | MCP clients that take a URL |
| HTTP/JSON + OpenAPI | `skillab-hub serve` ([openapi.json](openapi.json)) | GPT Actions, scripts, any language |
| CLI (`--json`) | `skillab-hub --json search pdf` | shell-capable agents |

Every result (CLI `--json`, HTTP, MCP `structuredContent`) carries a `suggestions` list of next steps.

Per-agent notes: [claude-code](claude-code.md) · [claude-desktop.json](claude-desktop.json) · [cursor](cursor.md) ·
[codex](codex.md) · [gemini-cli](gemini-cli.md) · [windsurf](windsurf.md) · [cline](cline.md) ·
[continue](continue.md) · [openai-gpts](openai-gpts.md) · [grok-bot](grok-bot.md) · [generic-http](generic-http.md) ·
[AGENTS-snippet](AGENTS-snippet.md) (paste into any AGENTS.md / GEMINI.md / rules file).

Config file locations below are the documented defaults at the time of writing; check your client's docs if one moved.
