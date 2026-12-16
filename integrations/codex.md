# OpenAI Codex CLI + skillab-hub

Instructions: `skillab-hub install pdf-tools --to codex --target .` merges a marked section into `AGENTS.md`
(existing content is kept; re-installing replaces only that section). Newer Codex builds may also read
SKILL.md folders; if yours does, `--to claude` keeps everything on demand.

MCP: add to `~/.codex/config.toml`:

```toml
[mcp_servers.skillab-hub]
command = "skillab-hub"
args = ["mcp"]
```
