"""MalSkill quarantine enforcement for the hub.

A skill that MalSkill's Fix it quarantined is never added, converted (exported) or installed by the hub.
The registry format is the one SkilLab-MalSkill writes, so the hub needs no extra dependency:

    <library root>/_quarantine/quarantine.json   {"version": 1, "entries": [...]}

Registries are read from SKILLAB_QUARANTINE (os.pathsep-separated), from the nearest _quarantine folder above a source
path, and from <hub home>/_quarantine. A skill is blocked when its path is inside a _quarantine folder, when its name was
quarantined and the replacement took another name, or when its SKILL.md body matches a quarantined original.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from .model import SkillError

QDIR = "_quarantine"
FM = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)


class QuarantinedSkill(SkillError):
    """The skill is quarantined and must not be added, exported or installed."""


def body_fingerprint(skill_md: str) -> str:
    text = FM.sub("", skill_md.replace("\r\n", "\n"), count=1)
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _load(path: Path) -> list[dict[str, Any]]:
    if path.is_dir():
        path = path / QDIR / "quarantine.json"
    try:
        return list(json.loads(path.read_text(encoding="utf-8")).get("entries", [])) if path.is_file() else []
    except (OSError, ValueError):
        return []


def registries(start: str | Path | None = None, home: str | Path | None = None) -> list[Path]:
    found = [Path(x) for x in os.environ.get("SKILLAB_QUARANTINE", "").split(os.pathsep) if x.strip()]
    if start is not None:
        s = Path(start).expanduser().resolve()
        for d in [s, *s.parents]:
            if (d / QDIR / "quarantine.json").is_file():
                found.append(d / QDIR / "quarantine.json")
                break
    if home is not None and (Path(home) / QDIR / "quarantine.json").is_file():
        found.append(Path(home) / QDIR / "quarantine.json")
    return found


def check(name: str | None, skill_md: str | None, path: str | Path | None = None,
          home: str | Path | None = None) -> dict[str, Any] | None:
    if path is not None and QDIR in Path(path).expanduser().resolve().parts:
        return {"id": name or Path(path).name, "reason": "this folder is inside the _quarantine area"}
    fp = body_fingerprint(skill_md) if skill_md else None
    for reg in registries(path, home):
        for e in _load(reg):
            if name and e.get("id") == name and e.get("replacement_id") != name:
                return e
            if fp and fp == e.get("original_body_sha256"):
                return e
    return None


def guard(name: str | None, skill_md: str | None, action: str, path: str | Path | None = None,
          home: str | Path | None = None) -> None:
    hit = check(name, skill_md, path, home)
    if hit:
        why = hit.get("reason") or "quarantined by MalSkill Fix it"
        raise QuarantinedSkill("%s is quarantined (%s), so the hub will not %s it. The clean replacement is %s."
                               % (name or path, why, action, hit.get("replacement_id") or "kept in the library"))
