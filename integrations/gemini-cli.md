# Gemini CLI + skillab-hub

Context: `skillab-hub install pdf-tools --to gemini --target .` merges a marked section into `GEMINI.md`.

MCP: add to `.gemini/settings.json` (project) or `~/.gemini/settings.json`:

```json
{ "mcpServers": { "skillab-hub": { "command": "skillab-hub", "args": ["mcp"] } } }
```
