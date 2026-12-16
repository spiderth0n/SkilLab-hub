# Windsurf + skillab-hub

Rules: `skillab-hub install pdf-tools --to windsurf --target .` writes `.windsurf/rules/pdf-tools.md` with
`trigger: model_decision`. Windsurf caps a rule file at 6,000 characters; the converter warns when a skill is longer.

MCP: add to `~/.codeium/windsurf/mcp_config.json`:

```json
{ "mcpServers": { "skillab-hub": { "command": "skillab-hub", "args": ["mcp"] } } }
```
