# Claude Code + skillab-hub

Install skills where Claude Code looks for them (project: `.claude/skills/`, personal: `~/.claude/skills/`):

```bash
skillab-hub install pdf-tools --to claude --target .claude/skills
```

Give Claude Code the hub itself as MCP tools (search/convert/install from inside a session):

```bash
claude mcp add skillab-hub -- skillab-hub mcp
```
