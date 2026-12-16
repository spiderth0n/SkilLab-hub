"""Import and export between the canonical Skill and each agent's native format.

Every exporter returns a :class:`Conversion` (relative paths -> bytes, plus warnings
about anything the target cannot represent). Every importer reads that output
back, so conversions can be round-trip checked with :func:`roundtrip_lossy`.
"""

from __future__ import annotations

import json
import mimetypes
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from .model import (
    DEFAULT_VERSION,
    Skill,
    SkillError,
    decode_entry,
    diff_fields,
    dump_frontmatter,
    encode_bytes,
    find_skill_md,
    make_executable,
    normalize_newlines,
    parse_frontmatter,
    read_skill_dir,
    read_tree,
    safe_rel,
    slugify,
)

RESOURCE_ROOT = ".skillab/resources"
_META_RE = re.compile(r"\n*<!-- skillab:meta (\{.*?\}) -->\s*\Z", re.S)
_NOTE_RE = re.compile(r"\A> Resources for this skill live in `[^`\n]+`\.\n*")
BLOCK_RE = re.compile(r"<!-- skillab:begin (?P<name>\S+) -->\n(?P<inner>.*?)\n?<!-- skillab:end (?P=name) -->\n?", re.S)
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_HEADING_RE = re.compile(r"^(#{1,6})(\s)")


@dataclass
class Conversion:
    format: str
    main: str = ""
    files: dict[str, bytes] = field(default_factory=dict)
    executable: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)
    sections: set[str] = field(default_factory=set)

    def text(self, rel: str | None = None) -> str:
        return self.files[rel or self.main].decode("utf-8")

    def encoded(self) -> dict[str, dict[str, str]]:
        return {rel: encode_bytes(data) for rel, data in sorted(self.files.items())}

    def write(self, out: Path | str) -> list[Path]:
        """Write the files under *out*; AGENTS.md-style files are merged, not overwritten."""
        out = Path(out)
        written = []
        for rel, data in sorted(self.files.items()):
            target = out.joinpath(*safe_rel(rel).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if rel in self.sections and target.is_file():
                merged = merge_sections(target.read_text(encoding="utf-8"), data.decode("utf-8"))
                data = merged.encode("utf-8")
            target.write_bytes(data)
            if rel in self.executable:
                make_executable(target)
            written.append(target)
        return written


# --- shared helpers -----------------------------------------------------------

def _meta_comment(skill: Skill, **more: Any) -> str:
    data: dict[str, Any] = {"name": skill.name, "version": skill.version, "tags": skill.tags}
    if skill.extra:
        data["extra"] = skill.extra
    data.update(more)
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True).replace("-->", "--\\u003e")
    return "<!-- skillab:meta %s -->" % payload


def _split_meta(body: str) -> tuple[str, dict[str, Any]]:
    match = _META_RE.search(body)
    if not match:
        return body, {}
    try:
        return body[: match.start()], json.loads(match.group(1))
    except ValueError:
        return body, {}


def resource_dir(name: str) -> str:
    return "%s/%s" % (RESOURCE_ROOT, name)


def _resource_note(name: str) -> str:
    return "> Resources for this skill live in `%s/`.\n\n" % resource_dir(name)


def _add_files(conv: Conversion, skill: Skill, base: str) -> None:
    for rel, data in skill.files.items():
        path = "%s/%s" % (base, rel)
        conv.files[path] = data
        if rel in skill.executable:
            conv.executable.add(path)


def _read_resources(root: Path, name: str) -> tuple[dict[str, bytes], set[str]]:
    folder = root.joinpath(*RESOURCE_ROOT.split("/"), name)
    if folder.is_dir():
        return read_tree(folder)
    return {}, set()


def _common_warnings(conv: Conversion, skill: Skill, label: str, native_meta: bool) -> None:
    if not native_meta and (skill.version != DEFAULT_VERSION or skill.tags or skill.extra):
        kept = ["version"] + (["tags"] if skill.tags else []) + sorted(skill.extra)
        conv.warnings.append(
            "%s has no native field for %s; kept in a <!-- skillab:meta --> comment that %s ignores."
            % (label, ", ".join(kept), label)
        )
    if skill.files:
        conv.warnings.append(
            "%s cannot bundle files: %d file(s) copied to %s/ and the instructions point there. "
            "Relative paths in the body (e.g. scripts/...) are not rewritten, and scripts never run on their own."
            % (label, len(skill.files), resource_dir(skill.name))
        )


def _shift_headings(body: str, delta: int) -> str:
    out, fenced = [], False
    for line in body.split("\n"):
        if _FENCE_RE.match(line):
            fenced = not fenced
        elif not fenced:
            match = _HEADING_RE.match(line)
            if match:
                level = max(1, min(6, len(match.group(1)) + delta))
                line = "#" * level + line[len(match.group(1)):]
        out.append(line)
    return "\n".join(out)


def _max_heading(body: str) -> int:
    level, fenced = 0, False
    for line in body.split("\n"):
        if _FENCE_RE.match(line):
            fenced = not fenced
        elif not fenced:
            match = _HEADING_RE.match(line)
            if match:
                level = max(level, len(match.group(1)))
    return level


def merge_sections(existing: str, new: str) -> str:
    """Insert or replace the skillab blocks of *new* inside an existing AGENTS.md/GEMINI.md."""
    result = normalize_newlines(existing)
    for block in BLOCK_RE.finditer(new):
        name = block.group("name")
        pattern = re.compile(
            r"<!-- skillab:begin %s -->\n.*?\n?<!-- skillab:end %s -->\n?" % (re.escape(name), re.escape(name)), re.S
        )
        text = block.group(0)
        if not text.endswith("\n"):
            text += "\n"
        if pattern.search(result):
            result = pattern.sub(lambda _m, t=text: t, result, count=1)
        else:
            result = result.rstrip("\n") + ("\n\n" if result.strip() else "") + text
    return result


def _pick(paths: list[Path], name: str | None, what: str) -> Path:
    if name:
        for path in paths:
            if path.stem == name:
                return path
    if len(paths) == 1:
        return paths[0]
    if not paths:
        raise SkillError("no %s found" % what)
    raise SkillError("several %s found (%s); pass a name" % (what, ", ".join(p.stem for p in paths)))


# --- Claude / Grok Bot skill folders --------------------------------------------

def export_folder(skill: Skill, key: str) -> Conversion:
    conv = Conversion(key, main="%s/SKILL.md" % skill.name)
    conv.files[conv.main] = skill.to_skill_md().encode("utf-8")
    _add_files(conv, skill, skill.name)
    return conv


def import_folder(path: Path, name: str | None = None) -> Skill:
    if path.is_dir() and find_skill_md(path) is None:
        candidates = sorted(p for p in path.iterdir() if find_skill_md(p) is not None)
        path = _pick(candidates, name, "skill folders")
    return read_skill_dir(path)


# --- rule files (Cursor, Windsurf, Cline, Continue) -----------------------------

@dataclass(frozen=True)
class RuleSpec:
    key: str
    label: str
    path: str
    depth: int
    frontmatter: Callable[[Skill], dict[str, Any]] | None
    limit: int | None = None


RULES: dict[str, RuleSpec] = {
    "cursor": RuleSpec(
        "cursor", "Cursor rules", ".cursor/rules/{name}.mdc", 3,
        lambda s: {"description": s.description, "globs": "", "alwaysApply": False},
    ),
    "windsurf": RuleSpec(
        "windsurf", "Windsurf rules", ".windsurf/rules/{name}.md", 3,
        lambda s: {"trigger": "model_decision", "description": s.description}, limit=6000,
    ),
    "cline": RuleSpec("cline", "Cline rules", ".clinerules/{name}.md", 2, None),
    "continue": RuleSpec(
        "continue", "Continue rules", ".continue/rules/{name}.md", 3,
        lambda s: {"name": s.name, "description": s.description, "alwaysApply": False},
    ),
}


def export_rule(skill: Skill, key: str) -> Conversion:
    spec = RULES[key]
    rel = spec.path.format(name=skill.name)
    conv = Conversion(key, main=rel)
    body = (_resource_note(skill.name) if skill.files else "") + skill.body
    if spec.frontmatter is None:
        text = "# %s\n\n%s\n\n%s\n\n%s\n" % (skill.name, skill.description, body, _meta_comment(skill, description=skill.description))
        conv.warnings.append(
            "Cline rules have no description field; Cline loads every file in .clinerules/ into every task, "
            "so this skill is always on instead of loading on demand."
        )
    else:
        text = dump_frontmatter(spec.frontmatter(skill), body + "\n\n" + _meta_comment(skill))
    conv.files[rel] = text.encode("utf-8")
    _add_files(conv, skill, resource_dir(skill.name))
    _common_warnings(conv, skill, spec.label, native_meta=False)
    if spec.limit and len(text) > spec.limit:
        conv.warnings.append(
            "%s are limited to %d characters per file; this one has %d and may be truncated."
            % (spec.label, spec.limit, len(text))
        )
    return conv


def import_rule(path: Path, key: str, name: str | None = None) -> Skill:
    spec = RULES[key]
    suffix = Path(spec.path).suffix
    if path.is_dir():
        folder = path.joinpath(*Path(spec.path).parent.parts)
        path = _pick(sorted(folder.glob("*" + suffix)) if folder.is_dir() else [], name, spec.label + " files")
    if not path.is_file():
        raise SkillError("not a file: %s" % path)
    text = path.read_text(encoding="utf-8")
    root = path.parents[spec.depth - 1]
    header_name = None
    if spec.frontmatter is None:
        body, meta = _split_meta(normalize_newlines(text).strip("\n"))
        description = meta.get("description", "")
        match = re.match(r"\A# ([^\n]+)\n\n(.*?)(?:\n\n|\n?\Z)", body, re.S)
        if match:
            header_name = match.group(1).strip()
            if "description" not in meta:
                description = match.group(2)
            body = body[match.end():]
    else:
        fm, rest = parse_frontmatter(text)
        body, meta = _split_meta(rest.strip("\n"))
        description = fm.get("description") or meta.get("description", "")
        header_name = fm.get("name")
    name = meta.get("name") or slugify(header_name or path.stem)
    body = _NOTE_RE.sub("", body.lstrip("\n"), count=1)
    files, exe = _read_resources(root, name)
    return Skill(
        name=name, description=str(description or ""), body=body,
        version=meta.get("version", DEFAULT_VERSION), tags=meta.get("tags", []),
        extra=meta.get("extra", {}), files=files, executable=exe,
    )


# --- AGENTS.md-style sections (generic, Codex, Gemini CLI) ------------------------

SECTIONS: dict[str, tuple[str, str]] = {
    "agents_md": ("AGENTS.md", "AGENTS.md"),
    "codex": ("AGENTS.md", "Codex (AGENTS.md)"),
    "gemini": ("GEMINI.md", "Gemini CLI (GEMINI.md)"),
}


def export_section(skill: Skill, key: str) -> Conversion:
    filename, label = SECTIONS[key]
    demote = _max_heading(skill.body) < 6
    body = _shift_headings(skill.body, 1) if demote else skill.body
    if skill.files:
        body = _resource_note(skill.name) + body
    block = "<!-- skillab:begin %s -->\n## Skill: %s\n\n> When to use: %s\n\n%s\n\n%s\n<!-- skillab:end %s -->\n" % (
        skill.name, skill.name, skill.description, body, _meta_comment(skill, demoted=demote), skill.name
    )
    conv = Conversion(key, main=filename)
    conv.files[filename] = block.encode("utf-8")
    conv.sections.add(filename)
    _add_files(conv, skill, resource_dir(skill.name))
    conv.warnings.append(
        "%s is read at the start of every session, so the skill is always in context instead of loading on "
        "demand; keep the body short." % label
    )
    if demote:
        conv.warnings.append("Headings in the body were shifted down one level to nest under '## Skill: %s'." % skill.name)
    _common_warnings(conv, skill, label, native_meta=False)
    return conv


def import_section(path: Path, key: str, name: str | None = None) -> Skill:
    filename, label = SECTIONS[key]
    if path.is_dir():
        path = path / filename
    if not path.is_file():
        raise SkillError("not a file: %s" % path)
    text = normalize_newlines(path.read_text(encoding="utf-8"))
    blocks = {m.group("name"): m.group("inner") for m in BLOCK_RE.finditer(text)}
    if not blocks:
        raise SkillError("no skillab sections in %s" % path)
    if name is None and len(blocks) > 1:
        raise SkillError("%s has several skills (%s); pass a name" % (path.name, ", ".join(blocks)))
    key_name = name or next(iter(blocks))
    if key_name not in blocks:
        raise SkillError("no section for %r in %s (have: %s)" % (key_name, path.name, ", ".join(blocks)))
    inner = blocks[key_name]
    match = re.match(r"\A## Skill: ([^\n]+)\n\n> When to use: ([^\n]*)\n\n", inner)
    description = ""
    if match:
        description = match.group(2)
        inner = inner[match.end():]
    body, meta = _split_meta(inner.strip("\n"))
    body = _NOTE_RE.sub("", body.lstrip("\n"), count=1)
    if meta.get("demoted"):
        body = _shift_headings(body, -1)
    skill_name = meta.get("name") or key_name
    files, exe = _read_resources(path.parent, skill_name)
    return Skill(
        name=skill_name, description=description, body=body, version=meta.get("version", DEFAULT_VERSION),
        tags=meta.get("tags", []), extra=meta.get("extra", {}), files=files, executable=exe,
    )


# --- OpenAI GPT / Assistants -----------------------------------------------------

def export_openai(skill: Skill) -> Conversion:
    rel = "%s.openai.json" % skill.name
    assistant = {
        "name": skill.name[:256],
        "description": skill.description[:512],
        "instructions": skill.body,
        "tools": [],
        "metadata": {
            "skillab_name": skill.name[:512],
            "skillab_version": skill.version[:512],
            "skillab_tags": ",".join(skill.tags)[:512],
        },
    }
    data = {
        "assistant": assistant,
        "skillab": {
            "description": skill.description,
            "tags": skill.tags,
            "extra": skill.extra,
            "files": {p: encode_bytes(b) for p, b in sorted(skill.files.items())},
            "executable": sorted(skill.executable),
        },
    }
    conv = Conversion("openai", main=rel)
    conv.files[rel] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if len(skill.description) > 512:
        conv.warnings.append("Assistant descriptions are capped at 512 characters; the full text is kept under 'skillab'.")
    if len(skill.body) > 8000:
        conv.warnings.append(
            "Custom GPT instructions are limited to 8,000 characters; this body has %d." % len(skill.body)
        )
    if skill.files:
        conv.warnings.append(
            "OpenAI has no skill folders: %d file(s) are embedded under 'skillab.files'. Upload them yourself "
            "(file search or code interpreter); scripts are not run." % len(skill.files)
        )
    conv.warnings.append(
        "Only the 'assistant' object is an OpenAI payload; POST that part to the Assistants API or paste "
        "'instructions' into a GPT. The agent sees no description-based trigger."
    )
    return conv


def import_openai(path: Path, name: str | None = None) -> Skill:
    if path.is_dir():
        path = _pick(sorted(path.glob("*.json")), name and name + ".openai", "OpenAI JSON files")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SkillError("OpenAI JSON must be an object")
    assistant = data.get("assistant") if isinstance(data.get("assistant"), dict) else data
    side = data.get("skillab") if isinstance(data.get("skillab"), dict) else {}
    meta = assistant.get("metadata") if isinstance(assistant.get("metadata"), dict) else {}
    files = {p: decode_entry(v) for p, v in (side.get("files") or {}).items()}
    return Skill(
        name=meta.get("skillab_name") or slugify(assistant.get("name") or path.stem.split(".")[0]),
        description=side.get("description") or assistant.get("description") or "",
        body=assistant.get("instructions") or "",
        version=meta.get("skillab_version") or DEFAULT_VERSION,
        tags=side.get("tags") if "tags" in side else meta.get("skillab_tags", ""),
        extra=side.get("extra") or {},
        files=files,
        executable=set(side.get("executable") or ()),
    )


# --- MCP prompt server -------------------------------------------------------------

def _mcp_template() -> str:
    return resources.files("skillab_hub").joinpath("templates/mcp_server.py.txt").read_text(encoding="utf-8")


def export_mcp(skill: Skill) -> Conversion:
    base = "%s-mcp" % skill.name
    manifest = {
        "server": {"name": "%s-skill" % skill.name, "version": skill.version},
        "prompts": [{
            "name": skill.name,
            "description": skill.description,
            "arguments": [{"name": "task", "description": "What the user wants done (optional).", "required": False}],
        }],
        "resources": [
            {
                "uri": "skill://%s/%s" % (skill.name, rel),
                "name": rel,
                "mimeType": mimetypes.guess_type(rel)[0] or "application/octet-stream",
            }
            for rel in sorted(skill.files)
        ],
        "skillab": skill.to_dict(include_files=False),
    }
    conv = Conversion("mcp", main="%s/prompts.json" % base)
    conv.files[conv.main] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    conv.files["%s/server.py" % base] = _mcp_template().encode("utf-8")
    conv.executable.add("%s/server.py" % base)
    readme = (
        "# %s (MCP prompt server)\n\nGenerated by skillab-hub from %s.\n\n"
        "Run with `python server.py` (stdio). It exposes the prompt `%s` and %d resource(s).\n\n"
        "Claude Desktop / Cursor / Gemini CLI config:\n\n```json\n%s\n```\n"
    ) % (skill.name, skill.ref, skill.name, len(skill.files), json.dumps(
        {"mcpServers": {base: {"command": "python", "args": ["/path/to/%s/server.py" % base]}}}, indent=2))
    conv.files["%s/README.md" % base] = readme.encode("utf-8")
    _add_files(conv, skill, "%s/resources" % base)
    conv.warnings.append(
        "MCP prompts are user-invoked (clients list them as slash commands or in a prompt picker); "
        "agents do not load them automatically the way they load skills."
    )
    if skill.executable:
        conv.warnings.append("Scripts are exposed as readable resources, not runnable MCP tools.")
    return conv


def import_mcp(path: Path, name: str | None = None) -> Skill:
    if path.is_dir():
        if (path / "prompts.json").is_file():
            path = path / "prompts.json"
        else:
            dirs = sorted(p for p in path.iterdir() if (p / "prompts.json").is_file())
            path = _pick(dirs, name and name + "-mcp", "MCP prompt folders") / "prompts.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    side = data.get("skillab")
    folder = path.parent / "resources"
    files, exe = read_tree(folder) if folder.is_dir() else ({}, set())
    if isinstance(side, dict):
        skill = Skill.from_dict({**side, "files": {}})
        return skill.replace(files=files, executable=exe)
    prompts = data.get("prompts") or []
    if not prompts:
        raise SkillError("no prompts in %s" % path)
    prompt = prompts[0]
    return Skill(name=slugify(prompt.get("name", "")), description=prompt.get("description", ""), files=files,
                 executable=exe)


# --- registry of formats -------------------------------------------------------------

@dataclass(frozen=True)
class Format:
    key: str
    label: str
    target: str
    on_demand: bool
    exporter: Callable[[Skill], Conversion]
    importer: Callable[[Path, str | None], Skill]
    notes: str = ""

    def info(self) -> dict[str, Any]:
        return {"key": self.key, "label": self.label, "target": self.target, "on_demand": self.on_demand,
                "notes": self.notes}


FORMATS: dict[str, Format] = {
    "claude": Format("claude", "Claude / Anthropic skill", "<skills>/<name>/SKILL.md", True,
                     lambda s: export_folder(s, "claude"), import_folder, "Lossless reference format."),
    "grokbot": Format("grokbot", "Grok Bot skill", "<skills>/<name>/SKILL.md", True,
                      lambda s: export_folder(s, "grokbot"), import_folder, "Same shape as Claude skills."),
    "cursor": Format("cursor", RULES["cursor"].label, ".cursor/rules/<name>.mdc", True,
                     lambda s: export_rule(s, "cursor"), lambda p, n: import_rule(p, "cursor", n),
                     "Agent-requested rule (description + alwaysApply: false)."),
    "windsurf": Format("windsurf", RULES["windsurf"].label, ".windsurf/rules/<name>.md", True,
                       lambda s: export_rule(s, "windsurf"), lambda p, n: import_rule(p, "windsurf", n),
                       "trigger: model_decision; 6,000 characters per rule."),
    "cline": Format("cline", RULES["cline"].label, ".clinerules/<name>.md", False,
                    lambda s: export_rule(s, "cline"), lambda p, n: import_rule(p, "cline", n),
                    "No description field; always on."),
    "continue": Format("continue", RULES["continue"].label, ".continue/rules/<name>.md", True,
                       lambda s: export_rule(s, "continue"), lambda p, n: import_rule(p, "continue", n),
                       "name + description + alwaysApply: false."),
    "codex": Format("codex", SECTIONS["codex"][1], "AGENTS.md", False,
                    lambda s: export_section(s, "codex"), lambda p, n: import_section(p, "codex", n),
                    "Marked section merged into AGENTS.md."),
    "gemini": Format("gemini", SECTIONS["gemini"][1], "GEMINI.md", False,
                     lambda s: export_section(s, "gemini"), lambda p, n: import_section(p, "gemini", n),
                     "Marked section merged into GEMINI.md."),
    "agents_md": Format("agents_md", "Generic AGENTS.md section", "AGENTS.md", False,
                        lambda s: export_section(s, "agents_md"), lambda p, n: import_section(p, "agents_md", n),
                        "Any agent that reads AGENTS.md."),
    "openai": Format("openai", "OpenAI GPT / Assistants JSON", "<name>.openai.json", False,
                     export_openai, import_openai, "assistant payload + skillab sidecar."),
    "mcp": Format("mcp", "MCP prompt server", "<name>-mcp/{prompts.json,server.py}", False,
                  export_mcp, import_mcp, "Generated stdio server; prompt + resources."),
}

ALIASES = {
    "anthropic": "claude", "skill": "claude", "skill.md": "claude", "grok": "grokbot", "grok-bot": "grokbot",
    "grok_bot": "grokbot", "mdc": "cursor", "cursor-rules": "cursor", "clinerules": "cline",
    "gemini-cli": "gemini", "gemini.md": "gemini", "agents": "agents_md", "agents-md": "agents_md",
    "agents.md": "agents_md", "gpt": "openai", "assistant": "openai", "assistants": "openai",
    "chatgpt": "openai", "mcp-prompt": "mcp", "mcp-prompts": "mcp",
}


def get_format(key: str) -> Format:
    norm = str(key).strip().lower()
    norm = ALIASES.get(norm, norm)
    if norm not in FORMATS:
        raise SkillError("unknown format %r; choose one of: %s" % (key, ", ".join(FORMATS)))
    return FORMATS[norm]


def export(skill: Skill, fmt: str) -> Conversion:
    if not skill.name:
        raise SkillError("a skill needs a name before it can be exported")
    return get_format(fmt).exporter(skill)


def detect_format(path: Path | str) -> str:
    p = Path(path)
    if p.is_dir():
        if find_skill_md(p) is not None:
            return "claude"
        if (p / "prompts.json").is_file():
            return "mcp"
        if any(find_skill_md(c) is not None for c in p.iterdir() if c.is_dir()):
            return "claude"
        for key, spec in RULES.items():
            if p.joinpath(*Path(spec.path).parent.parts).is_dir():
                return key
        if (p / "GEMINI.md").is_file():
            return "gemini"
        if (p / "AGENTS.md").is_file():
            return "agents_md"
        if list(p.glob("*.openai.json")):
            return "openai"
        raise SkillError("cannot detect the skill format in %s; pass --from" % p)
    name = p.name.lower()
    parts = [part.lower() for part in p.parts]
    if name == "skill.md":
        return "claude"
    if p.suffix.lower() == ".mdc" or ".cursor" in parts:
        return "cursor"
    for marker, key in ((".windsurf", "windsurf"), (".clinerules", "cline"), (".continue", "continue")):
        if marker in parts:
            return key
    if name == "gemini.md":
        return "gemini"
    if name == "agents.md":
        return "agents_md"
    if name == "prompts.json":
        return "mcp"
    if p.suffix.lower() == ".json":
        return "openai"
    raise SkillError("cannot detect the format of %s; pass --from" % p)


def import_path(path: Path | str, fmt: str | None = None, name: str | None = None) -> tuple[Skill, str]:
    p = Path(path).expanduser()
    if not p.exists():
        raise SkillError("no such file or folder: %s" % p)
    key = get_format(fmt).key if fmt else detect_format(p)
    try:
        return FORMATS[key].importer(p, name), key
    except (ValueError, KeyError, UnicodeDecodeError) as exc:
        raise SkillError("could not read %s as %s: %s" % (p, key, exc)) from exc


def roundtrip(skill: Skill, fmt: str) -> Skill:
    conv = export(skill, fmt)
    with tempfile.TemporaryDirectory(prefix="skillab-rt-") as tmp:
        conv.write(tmp)
        return import_path(Path(tmp) / conv.main, conv.format, skill.name)[0]


def roundtrip_lossy(skill: Skill, fmt: str) -> list[str]:
    """Canonical fields that do not survive export to *fmt* and import back."""
    return diff_fields(skill, roundtrip(skill, fmt))
