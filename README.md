# SkilLab-hub

I built SkilLab-hub to convert, catalogue, version and lint AI agent skills, so any agent on any platform can use them. I kept one canonical model of a skill in the middle, because every agent wants the same skill in a different shape.

A *skill* is a folder with a `SKILL.md` (YAML frontmatter with `name` and `description`, then Markdown
instructions) plus optional scripts and resources, the shape Anthropic's Claude Skills use. Here is what I put in it:

- **Converter**: Claude / Grok Bot skill folders, Cursor, Windsurf, Cline and Continue rules, Codex and
  generic `AGENTS.md` sections, Gemini CLI `GEMINI.md`, OpenAI GPT/Assistants JSON, and a generated MCP
  prompt server. I checked every export round-trip and reported lossy spots as warnings.
- **Library**: `add / list / search / show` over a local registry (folder + JSON index), full-text search over
  name, description, body and tags.
- **Version history**: semantic versions per skill, `diff skill@1.0.0 skill@1.1.0`, changelog, `bump`,
  `install` any version in any format, `pin` versions in a `skillab.lock.json`.
- **Lint**: required frontmatter, description quality (length, vague words, missing "Use when..." trigger,
  first person), broken file references, script shebangs and permissions, plus a suggested rewrite.
- **Conversational**: I made the chat rules-based and offline by default, and an LLM is used only if you configure one. `skillab-hub chat` understands "find me a skill for PDFs", "convert this to cursor
  rules", "what changed in 1.1?".
- **Suggestions everywhere**: I made every CLI command, HTTP response and MCP tool result end with a short list of
  next steps ("also export to Gemini", "lint found a vague description - suggested rewrite: ...",
  "3 similar skills exist", "bump to 1.1.0?").
- **Many doors, one core**: I put one core behind every door: CLI, Python library, MCP server (stdio and streamable HTTP), and a local HTTP/JSON
  API with an OpenAPI spec. Drop-in instructions for common agents are in [`integrations/`](integrations/).
- **Desktop and mobile**: an installable, offline-capable PWA to browse, search, preview exports and diff
  versions. Demo: **https://spiderth0n.github.io/SkilLab-hub/**

Part of **SkilLab**. Sibling: [SkilLab-test](https://github.com/spiderth0n/SkilLab-test), a test bench that runs
a skill against test prompts on several models. The shared skills collection is [SkilLab-SKILLS](https://github.com/spiderth0n/SkilLab-SKILLS), with 1,377 skills in four tiers. I built the hub to convert, catalogue, version and lint skills, but not to run or heal them, so skill executions and heal attempts are recorded by SkilLab-Router in the local audit log of the audit-log Sentinel skill.

## Quick start

```bash
pip install "git+https://github.com/spiderth0n/SkilLab-hub"     # Python 3.11+; Windows, macOS, Linux, Termux
skillab-hub add examples/skills          # (from a clone) adds 4 example skills, pdf-tools in two versions
skillab-hub search pdf
skillab-hub show pdf-tools
skillab-hub convert pdf-tools --to cursor            # print; add --out . to write files
skillab-hub diff pdf-tools@1.0.0 pdf-tools@1.1.0
skillab-hub lint examples/skills/misc-helper         # deliberately weak example
skillab-hub install pdf-tools@1.0.0 --to claude --target .claude/skills
skillab-hub chat                                     # talk to it
```

The library lives in `~/.skillab-hub`; change it with `--home` or `SKILLAB_HUB_HOME`. Add `--json` to any
command for machine output (it includes `suggestions`).

Sample output:

```text
$ skillab-hub search pdf
pdf-tools 1.1.0  [28]
    Extract text from PDFs, merge several PDFs into one, and fill PDF forms. Use when the user asks to r

Next:
  1) show pdf-tools
     $ skillab-hub show pdf-tools
  2) install pdf-tools into ./skills
     $ skillab-hub install pdf-tools --target skills
  3) also export pdf-tools to Gemini CLI (GEMINI.md)
     $ skillab-hub convert pdf-tools --to gemini --out .
```

## Format support

| Key | Target | Where it goes | On demand? | Round-trip | What is lossy / caveats |
|---|---|---|---|---|---|
| `claude` | Claude / Anthropic skill | `<skills>/<name>/SKILL.md` + files | yes | lossless | reference format |
| `grokbot` | Grok Bot skill | same as Claude | yes | lossless | same shape as Claude |
| `cursor` | Cursor rules | `.cursor/rules/<name>.mdc` | yes (Agent Requested) | lossless* | version/tags/extra kept in a `skillab:meta` comment Cursor ignores; files copied to `.skillab/resources/<name>/` |
| `windsurf` | Windsurf rules | `.windsurf/rules/<name>.md` | yes (`model_decision`) | lossless* | as Cursor; 6,000-character limit per rule is warned |
| `cline` | Cline rules | `.clinerules/<name>.md` | **no, always on** | lossless* | no description field; every rule loads in every task |
| `continue` | Continue rules | `.continue/rules/<name>.md` | yes | lossless* | as Cursor |
| `codex` | Codex (AGENTS.md) | marked section in `AGENTS.md` | **no, always on** | lossless* | merged into the file (other content kept); headings shifted one level |
| `gemini` | Gemini CLI | marked section in `GEMINI.md` | **no, always on** | lossless* | as Codex |
| `agents_md` | generic AGENTS.md | marked section in `AGENTS.md` | **no, always on** | lossless* | as Codex |
| `openai` | OpenAI GPT / Assistants | `<name>.openai.json` | no trigger | lossless* | description capped at 512, GPT instructions at 8,000 chars (warned); files embedded, not uploaded; scripts never run |
| `mcp` | MCP prompt server | `<name>-mcp/{prompts.json,server.py,resources/}` | user-invoked | lossless* | prompts are picked by the user, not auto-loaded; scripts are readable resources, not tools |

\* *Lossless* means the canonical fields (name, description, body, version, tags, extra frontmatter, files and
executable bits) come back identical after export → import, which the test suite checks for every format and
which `convert` re-checks on every run. It does **not** mean the target agent behaves the same: the caveats
column is what changes in practice, and `convert` prints it as warnings. Hand-written rules/sections without the
`skillab:meta` comment import fine but get default version `0.1.0` and no tags. Descriptions are normalised to
one line.

I made import auto-detect the format from the path (`SKILL.md`, `.mdc`, `.windsurf/`, `.clinerules/`, `.continue/`,
`GEMINI.md`, `AGENTS.md`, `prompts.json`, `*.json`); pass `--from` to override and `--name` to pick one skill
from a file holding several.

## Conversational mode and suggestions

```text
$ skillab-hub chat
you> find me a skill for PDFs
Found 1 for 'pdfs':
- pdf-tools 1.1.0: Extract text from PDFs, merge several PDFs into one, ...
Next:
  1) show pdf-tools
  ...
you> convert this to cursor rules
Converted pdf-tools@1.1.0 to Cursor rules: .cursor/rules/pdf-tools.mdc (+3 more files)
you> what changed in 1.1?
pdf-tools@1.0.0 -> pdf-tools@1.1.0. Changed: description; version; tags; body; files added: ...
you> 2          # runs suggestion 2
```

I made the rule-based parser run offline and keep context ("this", "it"). Type a number to run a suggestion. For
lines the rules don't understand, an LLM can be consulted. It is **off by default**:

| Variable | Meaning |
|---|---|
| `SKILLAB_HUB_LLM` | `openai` (any OpenAI-compatible server: OpenAI, Ollama, LM Studio, vLLM) or `anthropic` |
| `OPENAI_API_KEY` / `OPENAI_BASE_URL` | key and base URL (a local base URL needs no key) |
| `ANTHROPIC_API_KEY` | Anthropic key |
| `SKILLAB_HUB_MODEL` | model name (defaults: `gpt-4o-mini`, `claude-3-5-haiku-latest`) |

Only the chat line and the list of skill names are sent, and the LLM only picks an intent; all actions still run
locally. `--no-llm` forces rules only. The same chat is available as `POST /chat` and the MCP tool `chat`.

Suggestions are `{"text", "command", "intent"}` objects: `text` for people, `command` as the CLI equivalent,
`intent` for chat and the PWA chips to run directly.

The `new` wizard offers numbered choices and also accepts typed text at every step:

```text
$ skillab-hub new
Skill name (lowercase-with-hyphens): invoice parser
In a few words, what should it do? [invoice parser]: parse invoices into JSON
Pick a description:
  1) Parse invoices into JSON. Use when the user asks to parse invoices into JSON.
  2) Parse invoices into JSON. Use whenever the user mentions invoice parser.
  3) Parse invoices into JSON. Use when the user asks about ..., or mentions invoice parser.
Choose (number or type your own) [1]:
```

## For any agent, on any platform

| Door | Command | Notes |
|---|---|---|
| CLI | `skillab-hub ... [--json]` | every command |
| Python | `from skillab_hub.core import Hub` | `Hub().search("pdf")`, `.convert(...)`, `.install(...)` all return dicts with `suggestions` |
| MCP stdio | `skillab-hub mcp` (or `skillab-hub-mcp`) | tools: `search_skills`, `list_skills`, `get_skill`, `convert_skill`, `lint_skill`, `diff_skill`, `install_skill`, `chat` |
| MCP streamable HTTP | `skillab-hub serve` → `POST /mcp` | JSON responses (no SSE stream) |
| HTTP/JSON | `skillab-hub serve [--token T] [--cors]` | [OpenAPI spec](integrations/openapi.json); binds 127.0.0.1 |

MCP results put the payload (with `suggestions`) in `structuredContent` and as JSON text. HTTP clients can send an
inline `skill_md` (+ `files`) instead of a path to convert or lint skills that are not in the library.

Ready-made setup for Claude Code, Claude Desktop, Cursor, Codex, Gemini CLI, Windsurf, Cline, Continue, OpenAI
GPTs, Grok Bot and plain HTTP: see [`integrations/`](integrations/). [`AGENTS-snippet.md`](integrations/AGENTS-snippet.md)
tells any agent how to call the hub.

**Platforms.** Pure Python (deps: Typer, PyYAML), `pathlib` throughout, UTF-8 everywhere, LF line endings on
write. CI runs on Ubuntu, macOS and Windows with Python 3.11-3.13. On Windows, executable bits do not exist, so
the "script not executable" lint is skipped there. Termux on Android: `pkg install python` then the `pip install`
above should work (PyYAML falls back to pure Python); not tested on a device.

## Hook for SkilLab-test

[SkilLab-test](https://github.com/spiderth0n/SkilLab-test) runs skill folders against test prompts. Hand it any
version from the library as a standard SKILL.md folder:

```bash
skillab-hub install pdf-tools@1.1.0 --to claude --target bench
# then point SkilLab-test at bench/pdf-tools (see its README for the exact command)
skillab-hub install pdf-tools@1.0.0 --to claude --target bench-old   # compare two versions
```

It also works with any converted format: `--to cursor` / `--to gemini` write the files a given agent reads.
I built the two repos in parallel, so I made this hook rely only on the standard SKILL.md folder shape, not on
SkilLab-test's CLI.

## Web UI (PWA)

`skillab-hub build-site --out dist/site` builds a static site from your library (`--examples examples/skills`
builds the demo). It lists and searches skills, renders instructions, shows lint issues and the suggested
rewrite, previews every export format with its warnings, shows version history and diffs, and offers suggestion
chips on every view. It is mobile-first (works at 360 px), installable (manifest + icons) and works offline
(service worker precaches the app and data). All paths are relative, so any subfolder can host it. The Pages
workflow deploys the demo on every push to `main`.

`make run` serves it at http://127.0.0.1:8080.

## Replin: package as a desktop or mobile plugin

[Replin](https://github.com/spiderth0n/Replin) turns MCP servers into plugins for Claude Desktop, generic MCP
clients, Android and iOS. A manifest is in [`replin/sample-manifest.json`](replin/sample-manifest.json).

```bash
pip install git+https://github.com/spiderth0n/Replin
replin convert replin/sample-manifest.json claude_desktop --out dist/replin
replin convert replin/sample-manifest.json generic_mcp    --out dist/replin
replin convert replin/sample-manifest.json android_shell  --out dist/replin
replin convert replin/sample-manifest.json ios_shell      --out dist/replin
```

## Style-twin custom package flow (skeleton, on SkilLab-hub-V1)

I built `skillab-hub style-twin-draft` to turn the skills and Style Profile confirmed in the Router dashboard step into a **local draft** custom skill (`SKILL.md` + `skill.yaml`). I made it write nothing when the skill mix fails the Balance check or no delay is set, and it never publishes or imports anything. See [docs/style-twin-package.md](docs/style-twin-package.md).

## Quarantined skills

I made the hub never add, list, search, convert (export) or install skills that [MalSkill](https://github.com/spiderth0n/SkilLab-MalSkill) quarantined through Fix it. The hub reads `_quarantine/quarantine.json` from the nearest
`_quarantine` folder above a source path, from the hub home, and from the registries listed in `SKILLAB_QUARANTINE`.
A skill is blocked when it sits inside a `_quarantine` folder, when its name was quarantined and the replacement took
another name, or when its SKILL.md body matches a quarantined original.

## Architecture

```text
src/skillab_hub/
  model.py       canonical Skill, SKILL.md parse/write, semver, safe paths
  formats.py     11 import/export formats, round-trip check, AGENTS.md section merging
  registry.py    library: versions, search, diff, changelog, install, pin/lock
  lint.py        rules + description rewrite
  suggest.py     next-step suggestions
  core.py        Hub facade used by every door
  chat.py        intent parser + session; llm.py optional LLM fallback
  cli.py         Typer CLI (+ wizard)
  mcp_server.py  stdio MCP; api.py HTTP/JSON + OpenAPI + /mcp
  site.py, web/  static PWA
  templates/     the generated MCP prompt server
```

## Development

```bash
make install test lint demo     # or: pip install -e ".[dev]" && pytest -q && ruff check .
```

All tests run offline. LLM calls are tested with a fake transport.

## Limits and what is untested

- **Agent behaviour is not tested.** The tests prove the files round-trip and match each format's documented
  shape. Nobody has loaded the exports into Cursor, Windsurf, Cline, Continue, Codex, Gemini CLI or a GPT here.
  Real behaviour testing is SkilLab-test's job.
- **Format specs drift.** Rule frontmatter keys and config paths follow each tool's docs as of late 2026. If a tool
  changes them, the exporter needs an update.
- **Real LLM providers are untested.** Only the request shapes are tested, with a fake transport.
- **The registry is local only**: one folder and a JSON index, with no remote sharing or signing. It is fine for
  hundreds of skills. Search reads each skill's latest version, so it is not built for very large libraries.
- **The HTTP API** has no auth unless you pass `--token`. It can write files (`/install`, `convert --out`)
  wherever the server process can. Keep it on localhost.
- **The MCP streamable-HTTP endpoint** returns plain JSON. It has no SSE streaming and no session management.
- **The PWA is read-only** (a static build), and its diffs cover consecutive versions only.
- **Termux and iOS/Android via Replin** have not been run on a device.

## Quality gates

This repo is part of the [SkilLab project](https://github.com/users/spiderth0n/projects/2). Every SkilLab repo requires a
`nightly-gate / status` check on `main`: it fails when the project's nightly real-provider run (SkilLab-Router
`nightly.yml`) is failing or more than 26 hours old. Add the `nightly-override` label to a pull request to bypass it
(for example, a PR that fixes the nightly). Full rules, the rulesets and the board sync:
[SkilLab-Router README, "Quality gates"](https://github.com/spiderth0n/SkilLab-Router#quality-gates).

## License

MIT, see [LICENSE](LICENSE). End-user terms for packaged builds: [EULA.md](EULA.md).
