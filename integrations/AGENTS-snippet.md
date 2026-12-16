## Agent skills (skillab-hub)

A skill library is available through the `skillab-hub` CLI. Before a specialised task:

- `skillab-hub --json search "<task words>"` to find a skill; read `results[0]`.
- `skillab-hub --json show <name>` for its instructions and files.
- `skillab-hub install <name> --to claude --target .skills` to fetch it, then follow its SKILL.md.
- Every JSON result has `suggestions` (next steps with a `command`); prefer them over guessing.
