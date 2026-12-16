"""Validation and lint rules for skills, plus a heuristic description rewriter."""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from .model import NAME_RE, Skill, SkillError, is_semver, read_skill_dir
from .textutil import STOPWORDS, tokens

VAGUE = [
    "helps with", "help with", "various", "stuff", "things", "etc", "misc", "miscellaneous", "general purpose",
    "general-purpose", "useful", "anything", "everything", "and more", "a tool for", "deals with",
]
TRIGGER_RE = re.compile(
    r"\b(use (this|it|when|whenever|for|if|to)|when (the )?(user|you|asked|working|someone)|whenever|"
    r"if (the )?user|trigger(s|ed)?|invoke when)\b",
    re.I,
)
FIRST_PERSON_RE = re.compile(r"(^|[.!?]\s+)(I|I'm|I'll|I can|I will)\b|\bI (can|will|help)\b")
REF_DIRS = {"scripts", "references", "reference", "assets", "resources", "templates", "examples", "docs", "data"}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
CODE_RE = re.compile(r"`([A-Za-z0-9_./-]+)`")
SCRIPT_EXT = {".sh", ".bash", ".zsh", ".py", ".rb", ".pl"}
DESCRIPTION_CODES = {"E003", "W101", "W102", "W103", "W109"}


@dataclass
class Issue:
    code: str
    severity: str  # error | warning | info
    message: str
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def lint_skill(skill: Skill, folder_name: str | None = None, check_exec: bool | None = None) -> list[Issue]:
    if check_exec is None:
        check_exec = os.name != "nt"
    issues: list[Issue] = []

    def add(code: str, severity: str, message: str, hint: str = "") -> None:
        issues.append(Issue(code, severity, message, hint))

    if not skill.name:
        add("E002", "error", "frontmatter is missing 'name'", "Add 'name: my-skill' to the frontmatter.")
    elif not NAME_RE.match(skill.name) or len(skill.name) > 64:
        add("E004", "error", "name %r must be lowercase letters, digits and hyphens (max 64)" % skill.name)
    if folder_name and skill.name and folder_name.split("@")[0] != skill.name:
        add("W106", "warning", "folder %r does not match the skill name %r" % (folder_name, skill.name),
            "Rename the folder to %s/." % skill.name)
    if not is_semver(skill.version):
        add("E007", "error", "version %r is not MAJOR.MINOR.PATCH" % skill.version)

    desc = skill.description
    if not desc:
        add("E003", "error", "frontmatter is missing 'description'",
            "Say what the skill does and when to use it.")
    else:
        if len(desc) > 1024:
            add("E005", "error", "description is %d characters; the limit is 1024" % len(desc))
        elif len(desc) < 40:
            add("W101", "warning", "description is only %d characters; agents pick skills by it" % len(desc),
                "Say what it does and when to use it.")
        vague = [v for v in VAGUE if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(v), desc, re.I)]
        if vague:
            add("W102", "warning", "vague wording in description: %s" % ", ".join(vague),
                "Name concrete tasks, file types or tools.")
        if not TRIGGER_RE.search(desc):
            add("W103", "warning", "description does not say when to use the skill",
                "Add a 'Use when ...' sentence.")
        if FIRST_PERSON_RE.search(desc):
            add("W109", "warning", "description is written in the first person", "Write it in the third person.")

    body = skill.body
    if len(body.strip()) < 20:
        add("W104", "warning", "instructions body is empty or nearly empty")
    lines = body.count("\n") + 1 if body else 0
    if lines > 500:
        add("W107", "warning", "body is %d lines; consider moving detail into references/" % lines)

    for ref in sorted(_references(body)):
        clean = ref[2:] if ref.startswith("./") else ref
        clean = clean.rstrip("/")
        if clean == "SKILL.md" or clean in skill.files or any(p.startswith(clean + "/") for p in skill.files):
            continue
        add("E006", "error", "broken file reference: %s" % ref, "Add the file or fix the path.")

    for rel, data in sorted(skill.files.items()):
        ext = PurePosixPath(rel).suffix.lower()
        shebang = data.startswith(b"#!")
        in_scripts = rel.startswith("scripts/")
        if in_scripts and ext in SCRIPT_EXT and not shebang:
            add("W108", "info", "%s has no shebang line" % rel, "Add e.g. '#!/usr/bin/env python3'.")
        if shebang and check_exec and rel not in skill.executable:
            add("W105", "warning", "%s has a shebang but is not executable" % rel, "chmod +x %s" % rel)
    return issues


def _references(body: str) -> set[str]:
    refs: set[str] = set()
    for match in LINK_RE.finditer(body):
        target = match.group(1).split("#")[0]
        if not target or "://" in target or target.startswith(("mailto:", "/", "#")):
            continue
        refs.add(target)
    for match in CODE_RE.finditer(body):
        target = match.group(1)
        first = target[2:] if target.startswith("./") else target
        if "/" in first and first.split("/")[0] in REF_DIRS and "." in first.rsplit("/", 1)[-1]:
            refs.add(target)
    return refs


def lint_path(path: Path | str, check_exec: bool | None = None) -> tuple[Skill | None, list[Issue]]:
    path = Path(path)
    try:
        skill = read_skill_dir(path)
    except SkillError as exc:
        return None, [Issue("E001", "error", str(exc))]
    folder = path.parent.name if path.is_file() else path.name
    return skill, lint_skill(skill, folder, check_exec)


def summarize(issues: list[Issue]) -> dict[str, Any]:
    errors = sum(1 for i in issues if i.severity == "error")
    warnings = sum(1 for i in issues if i.severity == "warning")
    return {"errors": errors, "warnings": warnings, "ok": errors == 0}


def keywords(skill: Skill, n: int = 4, exclude: set[str] | None = None) -> list[str]:
    """Topic words for a description: tags first, then words that recur in headings/body (seen 2+ times)."""
    exclude = set(exclude or ()) | set(tokens(skill.name))
    counts: Counter[str] = Counter()
    for tag in skill.tags:
        if tag.lower() not in exclude:
            counts[tag.lower()] += 5
    for line in skill.body.splitlines():
        weight = 2 if line.lstrip().startswith("#") else 1
        for word in re.findall(r"[a-z][a-z0-9]{3,}", line.lower()):
            if word not in STOPWORDS and word not in exclude and word not in _GENERIC:
                counts[word] += weight
    return [w for w, c in counts.most_common() if c >= 2][:n]


_GENERIC = {"the", "and", "with", "file", "files", "run", "step", "steps", "instructions", "example", "examples",
            "output", "input", "then", "first", "make", "sure", "not", "only", "each", "one", "two", "how"}


def suggest_description(skill: Skill) -> str:
    """A concrete rewrite: strip vague words, keep the gist, add a 'Use when' trigger."""
    base = skill.description
    for vague in VAGUE:
        base = re.sub(r"(?<![\w-])%s(?![\w-])" % re.escape(vague), "", base, flags=re.I)
    base = re.sub(r"^(I|I'm|I can|I will)\s+", "", base.strip(), flags=re.I)
    base = re.sub(r"\s+", " ", base).strip(" ,;:.-")
    words = skill.name.replace("-", " ")
    if len(base) < 15:
        base = "Work with %s" % words + (": %s" % base if base else "")
    base = base[0].upper() + base[1:]
    if TRIGGER_RE.search(base):
        return (base + ".")[:1024]
    topics = keywords(skill, 4, exclude=set(tokens(base)))
    cue = ", ".join(topics) if topics else words
    return ("%s. Use when the user asks about %s, or mentions %s." % (base, cue, words))[:1024]
