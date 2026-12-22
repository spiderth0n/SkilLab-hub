"""Hub: the single facade the CLI, Python API, HTTP API, MCP server and chat all use.

Every public method returns a JSON-friendly dict that includes 'suggestions'.
"""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any

from . import formats
from . import quarantine as qq
from . import suggest as sg
from .lint import DESCRIPTION_CODES, lint_skill, suggest_description, summarize
from .model import Skill, SkillError, decode_entry, find_skill_md, parse_version, read_skill_dir, write_skill_dir
from .registry import Registry


class Hub:
    def __init__(self, home: Path | str | None = None) -> None:
        self.registry = Registry(home)
        self.lock = threading.RLock()

    # --- sources ------------------------------------------------------------
    def load(self, source: str | Path, fmt: str | None = None, name: str | None = None) -> tuple[Skill, str, str]:
        """Read a skill from a path (any supported format) or a registry spec ('name@1.2')."""
        path = Path(str(source)).expanduser()
        looks_like_path = path.exists() or any(c in str(source) for c in "/\\") or str(source).startswith(".")
        if looks_like_path:
            skill, key = formats.import_path(path, fmt, name)
            qq.guard(skill.name, skill.to_skill_md(), "load", path, self.registry.home)
            return skill, str(path), key
        skill = self.registry.get(str(source))
        qq.guard(skill.name, skill.to_skill_md(), "load", None, self.registry.home)
        return skill, skill.ref, "registry"

    def load_inline(self, skill_md: str, files: dict[str, Any] | None = None) -> Skill:
        return Skill.from_skill_md(skill_md, {k: decode_entry(v) for k, v in (files or {}).items()})

    # --- library ----------------------------------------------------------------
    def _quarantined(self, name: str, version: str | None = None) -> bool:
        try:
            skill = self.registry.get("%s@%s" % (name, version) if version else name)
        except SkillError:
            return False
        return qq.check(skill.name, skill.to_skill_md(), None, self.registry.home) is not None

    def list(self, tag: str | None = None) -> dict[str, Any]:
        items = [i for i in self.registry.summaries(tag) if not self._quarantined(i["name"], i["version"])]
        return {"skills": items, "count": len(items), "suggestions": sg.for_list(items)}

    def search(self, query: str, tag: str | None = None, limit: int = 10) -> dict[str, Any]:
        results = [x for x in self.registry.search(query, tag, limit) if not self._quarantined(x["name"], x.get("version"))]
        total = len(self.registry.names())
        return {"query": query, "results": results, "suggestions": sg.for_search(query, results, total)}

    def show(self, spec: str) -> dict[str, Any]:
        name, version = self.registry.resolve(spec)
        skill = self.registry.get("%s@%s" % (name, version))
        issues = lint_skill(skill)
        versions = self.registry.versions(name)
        similar = self.registry.similar(skill)
        data = skill.to_dict(include_files=False)
        data["ref"] = skill.ref
        return {
            "skill": data,
            "versions": versions,
            "changelog": self.registry.changelog(name),
            "lint": [i.to_dict() for i in issues],
            "similar": similar,
            "suggestions": sg.for_show(skill, versions, issues, similar),
        }

    def get(self, spec: str, include_files: bool = True) -> dict[str, Any]:
        skill = self.registry.get(spec)
        out = self.show(skill.ref)
        out["skill"] = dict(skill.to_dict(include_files=include_files), ref=skill.ref)
        out["skill_md"] = skill.to_skill_md()
        return out

    def add(self, source: str | Path, version: str | None = None, bump: str | None = None, message: str = "",
            force: bool = False, fmt: str | None = None) -> dict[str, Any]:
        path = Path(str(source)).expanduser()
        skills: list[Skill] = []
        subdirs: list[Path] = []
        if path.is_dir() and fmt is None and find_skill_md(path) is None:
            subdirs = [d for d in sorted(path.iterdir()) if d.is_dir() and find_skill_md(d) is not None]
            skills = sorted((read_skill_dir(d) for d in subdirs), key=lambda s: (s.name, parse_version(s.version)))
        if not skills:
            skills = [self.load(source, fmt)[0]]
        for d in subdirs or [path]:
            if qq.QDIR in d.resolve().parts:
                qq.guard(d.name, None, "add", d, self.registry.home)
        for skill in skills:
            qq.guard(skill.name, skill.to_skill_md(), "add", path if path.exists() else None, self.registry.home)
        single = len(skills) == 1
        added = []
        with self.lock:
            for skill in skills:
                info = self.registry.add(skill, version if single else None, bump if single else None, message, force)
                issues = lint_skill(skill)
                info["lint"] = summarize(issues)
                added.append(info)
        last = skills[-1].replace(version=added[-1]["version"])
        issues = lint_skill(last)
        similar = self.registry.similar(last)
        return {
            "added": added,
            "lint": [i.to_dict() for i in issues],
            "similar": similar,
            "suggestions": sg.for_add(last, added[-1]["version"], added[-1]["previous"], issues, similar),
        }

    def bump(self, name: str, part: str = "patch", message: str = "") -> dict[str, Any]:
        with self.lock:
            info = self.registry.bump(name, part, message)
        skill = self.registry.get("%s@%s" % (info["name"], info["version"]))
        return {"added": [info], "suggestions": sg.for_add(skill, info["version"], info["previous"], [], [])}

    def remove(self, spec: str) -> dict[str, Any]:
        with self.lock:
            out = self.registry.remove(spec)
        out["suggestions"] = sg.for_list(self.registry.summaries())[:2]
        return out

    def versions(self, name: str) -> dict[str, Any]:
        name = name.partition("@")[0]
        versions = self.registry.versions(name)
        return {"name": name, "versions": versions, "changelog": self.registry.changelog(name),
                "suggestions": sg.for_versions(name, versions)}

    def diff(self, a: str, b: str | None = None) -> dict[str, Any]:
        out = self.registry.diff(a, b)
        name, _, to_version = out["to"].partition("@")
        out["suggestions"] = sg.for_diff(name, self.registry.versions(name), to_version)
        return out

    # --- conversion / lint ----------------------------------------------------------
    def convert(self, source: str | Path | Skill, to: str, from_fmt: str | None = None, out: str | Path | None = None,
                name: str | None = None) -> dict[str, Any]:
        if isinstance(source, Skill):
            skill, origin, src_fmt = source, source.ref, "inline"
        else:
            skill, origin, src_fmt = self.load(source, from_fmt, name)
        qq.guard(skill.name, skill.to_skill_md(), "export", None, self.registry.home)
        target = formats.get_format(to)
        conv = formats.export(skill, target.key)
        lossy = formats.roundtrip_lossy(skill, target.key)
        warnings = list(conv.warnings)
        if lossy:
            warnings.append("Round-trip check: %s changed after re-importing the %s output."
                            % (", ".join(lossy), target.label))
        written = [str(p) for p in conv.write(out)] if out else []
        return {
            "source": origin, "from": src_fmt, "to": target.key, "label": target.label, "skill": skill.ref,
            "main": conv.main, "files": conv.encoded(), "written": written, "warnings": warnings,
            "roundtrip_ok": not lossy, "lossy_fields": lossy,
            "suggestions": sg.for_convert(skill.name, target.key, warnings, lossy, bool(out),
                                          src_fmt == "registry"),
        }

    def lint(self, source: str | Path | Skill, check_exec: bool | None = None) -> dict[str, Any]:
        in_registry = False
        folder = None
        if isinstance(source, Skill):
            skill: Skill | None = source
        else:
            try:
                skill, origin, kind = self.load(source)
            except SkillError as exc:
                from .lint import Issue
                issue = Issue("E001", "error", str(exc))
                return {"skill": None, "issues": [issue.to_dict()], **summarize([issue]),
                        "suggested_description": None, "suggestions": sg.for_lint(None, [issue], False)}
            in_registry = kind == "registry"
            path = Path(str(source))
            if not in_registry and path.exists():
                folder = path.parent.name if path.is_file() else path.name
        issues = lint_skill(skill, folder, check_exec)
        rewrite = suggest_description(skill) if {i.code for i in issues} & DESCRIPTION_CODES else None
        return {"skill": skill.ref, "issues": [i.to_dict() for i in issues], **summarize(issues),
                "suggested_description": rewrite, "suggestions": sg.for_lint(skill, issues, in_registry)}

    def formats(self) -> dict[str, Any]:
        return {"formats": [f.info() for f in formats.FORMATS.values()], "suggestions": sg.for_formats()}

    # --- install / pin ------------------------------------------------------------------
    def install(self, spec: str, target: str | Path = ".", fmt: str = "claude") -> dict[str, Any]:
        with self.lock:
            out = self.registry.install(spec, target, fmt)
        out["suggestions"] = sg.for_install(out["name"], out["format"], str(target))
        return out

    def install_locked(self, target: str | Path = ".") -> dict[str, Any]:
        with self.lock:
            items = self.registry.install_locked(target)
        return {"installed": items, "suggestions": sg.for_list(self.registry.summaries())[:2]}

    def pin(self, spec: str, target: str | Path = ".", fmt: str = "claude") -> dict[str, Any]:
        with self.lock:
            out = self.registry.pin(spec, target, fmt)
        out["suggestions"] = [sg.S("install it now", "skillab-hub install %s --target %s --to %s"
                                   % (out["name"], target, out["format"]), "install", skill=out["name"],
                                   version=out["version"], target=str(target), to=out["format"])]
        return out

    # --- authoring -------------------------------------------------------------------------
    def new_skill(self, name: str, description: str, tags: list[str] | None = None,
                  resources: list[str] | None = None, out: str | Path = ".") -> dict[str, Any]:
        skill = scaffold(name, description, tags or [], resources or [])
        dest = write_skill_dir(skill, Path(out) / skill.name)
        issues = lint_skill(skill)
        sugg = [sg.S("add it to the library", "skillab-hub add %s" % dest)]
        sugg += sg.lint_suggestions(skill, issues)[:1]
        sugg += sg.export_options(skill.name, n=1)
        return {"path": str(dest), "skill": skill.to_dict(include_files=False), "lint": [i.to_dict() for i in issues],
                "suggestions": sugg[:sg.MAX]}


def scaffold(name: str, description: str, tags: list[str], resources: list[str]) -> Skill:
    from .model import slugify

    slug = slugify(name)
    title = slug.replace("-", " ").title()
    files: dict[str, bytes] = {}
    exe: set[str] = set()
    body = ["# %s" % title, "", "## When to use", "", description, "", "## Instructions", "",
            "1. Restate the user's goal in one sentence.", "2. Do the task step by step.",
            "3. Check the result before you reply."]
    if "scripts" in resources:
        files["scripts/run.py"] = (
            "#!/usr/bin/env python3\n\"\"\"Starter helper for %s.\"\"\"\n\nimport sys\n\n\n"
            "def main(argv):\n    print(\"%s:\", \" \".join(argv) or \"(no args)\")\n    return 0\n\n\n"
            "if __name__ == \"__main__\":\n    raise SystemExit(main(sys.argv[1:]))\n" % (slug, slug)
        ).encode("utf-8")
        exe.add("scripts/run.py")
        body += ["", "## Scripts", "", "Run `scripts/run.py` with the inputs; it prints a summary."]
    if "references" in resources:
        files["references/notes.md"] = ("# %s reference\n\nDetail the agent reads only when needed.\n" % title).encode()
        body += ["", "## Reference", "", "Read [references/notes.md](references/notes.md) for edge cases."]
    return Skill(name=slug, description=description, body="\n".join(body), version="0.1.0", tags=tags,
                 files=files, executable=exe)


def default_hub() -> Hub:
    return Hub(os.environ.get("SKILLAB_HUB_HOME"))


def inline_source(skill_md: str, files: dict[str, Any] | None = None) -> tuple[Skill, tempfile.TemporaryDirectory]:
    """Materialise an inline SKILL.md (+files) to a temp folder, e.g. for HTTP clients."""
    tmp = tempfile.TemporaryDirectory(prefix="skillab-inline-")
    skill = Skill.from_skill_md(skill_md, {k: decode_entry(v) for k, v in (files or {}).items()})
    write_skill_dir(skill, Path(tmp.name) / (skill.name or "skill"))
    return skill, tmp
