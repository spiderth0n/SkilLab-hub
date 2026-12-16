# Any language / plain HTTP + skillab-hub

```bash
skillab-hub serve                       # http://127.0.0.1:8765, add --token for auth, --cors for browsers
curl -s localhost:8765/search?q=pdf
curl -s localhost:8765/skills/pdf-tools%401.0.0
curl -s -X POST localhost:8765/convert -H 'content-type: application/json' \
     -d '{"source":"pdf-tools","to":"gemini"}'
curl -s -X POST localhost:8765/install -H 'content-type: application/json' \
     -d '{"spec":"pdf-tools","target":"./skills","to":"claude"}'
curl -s -X POST localhost:8765/chat -H 'content-type: application/json' \
     -d '{"message":"find me a skill for PDFs","session":"me"}'
```

Send an inline `skill_md` (and optional `files`) instead of `source` to convert or lint without adding it.
MCP over HTTP: POST JSON-RPC to `/mcp`. Full spec: [openapi.json](openapi.json).
