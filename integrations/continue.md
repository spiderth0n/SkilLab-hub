# Continue + skillab-hub

Rules: `skillab-hub install pdf-tools --to continue --target .` writes `.continue/rules/pdf-tools.md`
(`name`, `description`, `alwaysApply: false`).

MCP: create `.continue/mcpServers/skillab-hub.yaml`:

```yaml
name: skillab-hub
version: 0.1.0
schema: v1
mcpServers:
  - name: skillab-hub
    command: skillab-hub
    args: ["mcp"]
```
