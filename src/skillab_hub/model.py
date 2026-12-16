"""Canonical skill model: the one in-memory shape every format converts to and from.

A skill is a folder with a SKILL.md (YAML frontmatter with name and description,
then Markdown instructions) plus optional scripts and resources.
"""

from __future__ import annotations

import base64
import dataclasses
import datetime as _dt
import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
_FM_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".ruff_cache"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}
DEFAULT_VERSION = "0.1.0"
FIELDS = ("name", "description", "body", "version", "tags", "extra", "files", "executable")


class SkillError(Exception):
    """Raised for unreadable or invalid skills, bad specs and failed conversions."""


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug[:64].strip("-") or "skill"


def _plain(value: Any) -> Any:
    """Make YAML values JSON-friendly (dates become ISO strings)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, _dt.date | _dt.datetime):
        return value.isoformat()
    return value


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Split '---' YAML frontmatter from a Markdown document."""
    text = normalize_newlines(text).lstrip("\ufeff")
    match = _FM_RE.match(text)
    if not match:
        return {}, text
    try:
        data = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise SkillError("invalid YAML frontmatter: %s" % exc) from exc
    if not isinstance(data, dict):
        raise SkillError("frontmatter must be a YAML mapping")
    return _plain(data), text[match.end():]


def dump_frontmatter(data: dict[str, Any], body: str) -> str:
    fm = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=10_000).strip()
    body = body.strip("\n")
    return ("---\n%s\n---\n\n%s\n" % (fm, body)) if body else ("---\n%s\n---\n" % fm)


def parse_version(version: str) -> tuple[int, int, int, int, str]:
    match = SEMVER_RE.match(str(version).strip())
    if not match:
        raise SkillError("not a semantic version (MAJOR.MINOR.PATCH): %r" % version)
    pre = match.group(4)
    return int(match[1]), int(match[2]), int(match[3]), 0 if pre else 1, pre or ""


def is_semver(version: str) -> bool:
    return bool(SEMVER_RE.match(str(version).strip()))


def bump_version(version: str, part: str = "patch") -> str:
    major, minor, patch = parse_version(version)[:3]
    if part == "major":
        return "%d.0.0" % (major + 1)
    if part == "minor":
        return "%d.%d.0" % (major, minor + 1)
    if part == "patch":
        return "%d.%d.%d" % (major, minor, patch + 1)
    raise SkillError("bump must be major, minor or patch, not %r" % part)


def split_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = tags.split(",")
    out: list[str] = []
    for tag in tags:
        tag = str(tag).strip()
        if tag and tag not in out:
            out.append(tag)
    return out


def encode_bytes(data: bytes) -> dict[str, str]:
    try:
        return {"text": data.decode("utf-8")}
    except UnicodeDecodeError:
        return {"base64": base64.b64encode(data).decode("ascii")}


def decode_entry(entry: Any) -> bytes:
    if isinstance(entry, str):
        return entry.encode("utf-8")
    if isinstance(entry, dict) and "base64" in entry:
        return base64.b64decode(entry["base64"])
    if isinstance(entry, dict) and "text" in entry:
        return str(entry["text"]).encode("utf-8")
    raise SkillError("file entries must be a string or {text|base64}")


@dataclass
class Skill:
    name: str
    description: str = ""
    body: str = ""
    version: str = DEFAULT_VERSION
    tags: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    executable: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.name = str(self.name or "").strip()
        self.description = " ".join(str(self.description or "").split())
        self.body = normalize_newlines(str(self.body or "")).strip("\n")
        self.version = str(self.version or DEFAULT_VERSION).strip()
        self.tags = split_tags(self.tags)
        self.extra = _plain(dict(self.extra or {}))
        self.files = {safe_rel(k).as_posix(): bytes(v) for k, v in (self.files or {}).items()}
        self.executable = {safe_rel(p).as_posix() for p in (self.executable or ()) if safe_rel(p).as_posix() in self.files}

    # --- SKILL.md -----------------------------------------------------------
    def frontmatter(self) -> dict[str, Any]:
        fm: dict[str, Any] = {"name": self.name, "description": self.description}
        meta: dict[str, Any] = {}
        for key, value in self.extra.items():
            if key == "metadata":
                if isinstance(value, dict):
                    meta.update(value)
            else:
                fm[key] = value
        meta["version"] = self.version
        if self.tags:
            meta["tags"] = ", ".join(self.tags)
        fm["metadata"] = meta
        return fm

    def to_skill_md(self) -> str:
        return dump_frontmatter(self.frontmatter(), self.body)

    @classmethod
    def from_skill_md(cls, text: str, files: dict[str, bytes] | None = None,
                      executable: set[str] | None = None) -> Skill:
        fm, body = parse_frontmatter(text)
        return cls.from_frontmatter(fm, body, files, executable)

    @classmethod
    def from_frontmatter(cls, fm: dict[str, Any], body: str, files: dict[str, bytes] | None = None,
                         executable: set[str] | None = None) -> Skill:
        fm = dict(fm)
        raw_meta = fm.pop("metadata", None)
        meta = dict(raw_meta) if isinstance(raw_meta, dict) else {}
        version = fm.pop("version", None) or meta.get("version") or DEFAULT_VERSION
        meta.pop("version", None)
        tags = fm.pop("tags", None) or meta.get("tags") or []
        meta.pop("tags", None)
        name = str(fm.pop("name", "") or "")
        description = str(fm.pop("description", "") or "")
        extra = dict(fm)
        if meta:
            extra["metadata"] = meta
        return cls(name=name, description=description, body=body, version=str(version), tags=tags,
                   extra=extra, files=dict(files or {}), executable=set(executable or ()))

    # --- JSON ---------------------------------------------------------------
    def to_dict(self, include_files: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "tags": list(self.tags),
            "extra": self.extra,
            "body": self.body,
        }
        if include_files:
            data["files"] = {p: encode_bytes(b) for p, b in sorted(self.files.items())}
            data["executable"] = sorted(self.executable)
        else:
            data["files"] = sorted(self.files)
            data["executable"] = sorted(self.executable)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Skill:
        files = data.get("files") or {}
        if isinstance(files, list):
            files = {}
        return cls(
            name=data.get("name", ""),
            description=data.get("description", ""),
            body=data.get("body", ""),
            version=data.get("version") or DEFAULT_VERSION,
            tags=data.get("tags") or [],
            extra=data.get("extra") or {},
            files={p: decode_entry(v) for p, v in files.items()},
            executable=set(data.get("executable") or ()),
        )

    def fingerprint(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()

    def replace(self, **changes: Any) -> Skill:
        return dataclasses.replace(self, **changes)

    @property
    def ref(self) -> str:
        return "%s@%s" % (self.name, self.version)


def diff_fields(a: Skill, b: Skill, check_exec: bool | None = None) -> list[str]:
    """Names of the canonical fields that differ between two skills."""
    if check_exec is None:
        check_exec = os.name != "nt"
    out = []
    for name in FIELDS:
        if name == "executable" and not check_exec:
            continue
        if getattr(a, name) != getattr(b, name):
            out.append(name)
    return out


# --- filesystem ---------------------------------------------------------------

def safe_rel(rel: str | PurePosixPath) -> PurePosixPath:
    """Validate a relative path stored in a skill (no absolute paths, drives or '..')."""
    path = PurePosixPath(str(rel).replace("\\", "/"))
    if path.is_absolute() or not path.parts or ".." in path.parts or ":" in path.parts[0]:
        raise SkillError("unsafe relative path in skill: %r" % str(rel))
    return path


def is_executable(path: Path) -> bool:
    return os.name != "nt" and bool(path.stat().st_mode & stat.S_IXUSR)


def make_executable(path: Path) -> None:
    if os.name != "nt":
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def read_tree(root: Path, exclude: set[str] | None = None) -> tuple[dict[str, bytes], set[str]]:
    files: dict[str, bytes] = {}
    exe: set[str] = set()
    exclude = exclude or set()
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts) or path.name in SKIP_FILES or not path.is_file():
            continue
        key = rel.as_posix()
        if key in exclude:
            continue
        files[key] = path.read_bytes()
        if is_executable(path):
            exe.add(key)
    return files, exe


def write_files(dest: Path, files: dict[str, bytes], executable: set[str]) -> list[Path]:
    written = []
    for rel, data in sorted(files.items()):
        target = dest.joinpath(*safe_rel(rel).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if rel in executable:
            make_executable(target)
        written.append(target)
    return written


def find_skill_md(folder: Path) -> Path | None:
    """SKILL.md (any case), using the real on-disk name (matters on case-insensitive filesystems)."""
    if not folder.is_dir():
        return None
    matches = sorted(c for c in folder.iterdir() if c.is_file() and c.name.lower() == "skill.md")
    for child in matches:
        if child.name == "SKILL.md":
            return child
    return matches[0] if matches else None


def read_skill_dir(path: Path | str) -> Skill:
    root = Path(path)
    if root.is_file() and root.name.lower() == "skill.md":
        root = root.parent
    md = find_skill_md(root)
    if md is None:
        raise SkillError("no SKILL.md in %s" % root)
    files, exe = read_tree(root, exclude={md.name})
    skill = Skill.from_skill_md(md.read_text(encoding="utf-8"), files, exe)
    if not skill.name:
        skill.name = slugify(root.name.split("@")[0])
    return skill


def write_skill_dir(skill: Skill, dest: Path | str) -> Path:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "SKILL.md").write_text(skill.to_skill_md(), encoding="utf-8", newline="\n")
    write_files(dest, skill.files, skill.executable)
    return dest
