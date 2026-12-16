# Cursor + skillab-hub

Rules: `skillab-hub install pdf-tools --to cursor --target .` writes `.cursor/rules/pdf-tools.mdc`
(Agent Requested: `alwaysApply: false` + description) and copies bundled files to `.skillab/resources/pdf-tools/`.

MCP: add to `.cursor/mcp.json` (project) or `~/.cursor/mcp.json`:

```json
{ "mcpServers": { "skillab-hub": { "command": "skillab-hub", "args": ["mcp"] } } }
```
