# Cline + skillab-hub

Rules: `skillab-hub install pdf-tools --to cline --target .` writes `.clinerules/pdf-tools.md`.
Cline loads every file in `.clinerules/`, so the skill is always on (no description-based trigger).

MCP: Cline's MCP Servers panel → Configure → `cline_mcp_settings.json`:

```json
{ "mcpServers": { "skillab-hub": { "command": "skillab-hub", "args": ["mcp"] } } }
```
