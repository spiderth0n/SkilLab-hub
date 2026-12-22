"""Local skill library: a directory of versioned skill folders plus a JSON index."""

from __future__ import annotations

import datetime as _dt
import difflib
import json
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from . import formats
from .model import (
    NAME_RE,
    Skill,
    SkillError,
    bump_version,
    encode_bytes,
    parse_version,
    read_skill_dir,
    write_skill_dir,
)
from .textutil import content_tokens, tokens

LOCK_NAME = "skillab.lock.json"


def default_home() -> Path:
    env = os.environ.get("SKILLAB_HUB_HOME")
    return Path(env).expanduser() if env else Path.home() / ".skillab-hub"


def _today() -> str:
    return _dt.datetime.now(_dt.UTC).date().isoformat()


def _text_or_none(data: bytes) -> str | None:
    enc = encode_bytes(data)
    return enc.get("text")


class Registry:
    def __init__(self, home: Path | str | None = None) -> None:
        self.home = Path(home).expanduser() if home else default_home()

    # --- index ------------------------------------------------------------
    @property
    def index_path(self) -> Path:
        return self.home / "index.json"

    def load(self) -> dict[str, Any]:
        if not self.index_path.is_file():
            return {"format": 1, "skills": {}}
        return json.loads(self.index_path.read_text(encoding="utf-8"))

    def save(self, data: dict[str, Any]) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        tmp = self.index_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.index_path)

    def skill_dir(self, name: str, version: str) -> Path:
        return self.home / "skills" / name / version

    def names(self) -> list[str]:
        return sorted(self.load()["skills"])

    def versions(self, name: str) -> list[str]:
        entry = self.load()["skills"].get(name)
        if not entry:
            raise SkillError(self._unknown(name))
        return sorted(entry["versions"], key=parse_version)

    def latest(self, name: str) -> str:
        return self.versions(name)[-1]

    def _unknown(self, name: str) -> str:
        close = difflib.get_close_matches(name, self.names(), n=3, cutoff=0.5)
        hint = "; did you mean %s?" % ", ".join(close) if close else ""
        return "unknown skill %r%s" % (name, hint)

    def resolve(self, spec: str) -> tuple[str, str]:
        """'name', 'name@latest', 'name@1.2.0' or a prefix like 'name@1.2' -> (name, version)."""
        name, _, want = str(spec).strip().partition("@")
        name = name.strip()
        versions = self.versions(name)
        want = want.strip().lstrip("v")
        if not want or want == "latest":
            return name, versions[-1]
        if want in versions:
            return name, want
        matches = [v for v in versions if v.startswith(want + ".")]
        if matches:
            return name, matches[-1]
        raise SkillError("%s has no version %s (have: %s)" % (name, want, ", ".join(versions)))

    def get(self, spec: str) -> Skill:
        name, version = self.resolve(spec)
        return read_skill_dir(self.skill_dir(name, version))

    def meta(self, name: str, version: str) -> dict[str, Any]:
        return dict(self.load()["skills"][name]["versions"][version])

    # --- writes -------------------------------------------------------------
    def add(self, skill: Skill, version: str | None = None, bump: str | None = None, message: str = "",
            force: bool = False) -> dict[str, Any]:
        if not skill.name:
            raise SkillError("the skill has no name")
        if not NAME_RE.match(skill.name) or len(skill.name) > 64:
            raise SkillError("invalid skill name %r: use lowercase letters, digits and hyphens" % skill.name)
        data = self.load()
        entry = data["skills"].setdefault(skill.name, {"versions": {}})
        existing = sorted(entry["versions"], key=parse_version)
        if bump:
            version = bump_version(existing[-1], bump) if existing else skill.version
        version = (version or skill.version).strip().lstrip("v")
        parse_version(version)
        if version in entry["versions"] and not force:
            same = entry["versions"][version].get("sha256") == skill.replace(version=version).fingerprint()
            if same:
                raise SkillError("%s@%s is already in the library (identical)" % (skill.name, version))
            raise SkillError("%s@%s already exists with different content; bump the version" % (skill.name, version))
        skill = skill.replace(version=version)
        dest = self.skill_dir(skill.name, version)
        if dest.exists():
            shutil.rmtree(dest)
        write_skill_dir(skill, dest)
        older = [v for v in existing if parse_version(v) < parse_version(version)]
        previous = older[-1] if older else None
        entry["versions"][version] = {
            "description": skill.description,
            "tags": skill.tags,
            "added": _today(),
            "message": message or ("Initial version" if not existing else "Version %s" % version),
            "sha256": skill.fingerprint(),
        }
        self.save(data)
        return {"name": skill.name, "version": version, "previous": previous, "path": str(dest)}

    def bump(self, name: str, part: str = "patch", message: str = "") -> dict[str, Any]:
        skill = self.get(name)
        return self.add(skill, bump=part, message=message or "Bump %s" % part)

    def remove(self, spec: str) -> dict[str, Any]:
        name, _, version = spec.partition("@")
        data = self.load()
        if name not in data["skills"]:
            raise SkillError(self._unknown(name))
        if version:
            name, version = self.resolve(spec)
            del data["skills"][name]["versions"][version]
            shutil.rmtree(self.skill_dir(name, version), ignore_errors=True)
            removed = [version]
            if not data["skills"][name]["versions"]:
                del data["skills"][name]
        else:
            removed = sorted(data["skills"].pop(name)["versions"], key=parse_version)
            shutil.rmtree(self.home / "skills" / name, ignore_errors=True)
        self.save(data)
        return {"name": name, "removed": removed}

    # --- reads ----------------------------------------------------------------
    def summaries(self, tag: str | None = None) -> list[dict[str, Any]]:
        data = self.load()["skills"]
        out = []
        for name in sorted(data):
            versions = sorted(data[name]["versions"], key=parse_version)
            meta = data[name]["versions"][versions[-1]]
            if tag and tag.lower() not in [t.lower() for t in meta.get("tags", [])]:
                continue
            out.append({"name": name, "version": versions[-1], "description": meta.get("description", ""),
                        "tags": meta.get("tags", []), "versions": versions})
        return out

    def changelog(self, name: str) -> list[dict[str, Any]]:
        entry = self.load()["skills"].get(name)
        if not entry:
            raise SkillError(self._unknown(name))
        versions = sorted(entry["versions"], key=parse_version, reverse=True)
        return [{"version": v, "added": entry["versions"][v].get("added", ""),
                 "message": entry["versions"][v].get("message", "")} for v in versions]

    def search(self, query: str, tag: str | None = None, limit: int = 10, match_all: bool = True) -> list[dict[str, Any]]:
        q = content_tokens(query)
        scored: list[tuple[int, bool, dict[str, Any]]] = []
        for summary in self.summaries(tag):
            skill = self.get("%s@%s" % (summary["name"], summary["version"]))
            name_t = tokens(skill.name)
            tag_t = set(tokens(" ".join(skill.tags)))
            desc_c = Counter(tokens(skill.description))
            body_c = Counter(tokens(skill.body))
            words = set(desc_c) | set(body_c)
            score, matched = 0, 0
            for t in q:
                s = 0
                if t in name_t:
                    s += 8
                elif any(n.startswith(t) for n in name_t):
                    s += 4
                if t in tag_t:
                    s += 6
                s += 3 * min(desc_c[t], 3) + min(body_c[t], 5)
                if not s and len(t) >= 3 and any(w.startswith(t) for w in words):
                    s = 1
                if s:
                    matched += 1
                    score += s
            if not q or score:
                hit = dict(summary, score=score, snippet=_snippet(skill.body, q))
                scored.append((score, matched == len(q), hit))
        full = [s for s in scored if s[1]]
        pool = (full or scored) if match_all else scored
        pool.sort(key=lambda s: (-s[0], s[2]["name"]))
        results = [s[2] for s in pool[:limit]]
        for r in results:
            r["partial"] = not full and bool(q)
        return results

    def similar(self, skill: Skill, limit: int = 3) -> list[str]:
        query = " ".join(content_tokens(skill.name.replace("-", " ") + " " + " ".join(skill.tags)))
        hits = self.search(query, limit=limit + 1, match_all=False) if query else []
        return [h["name"] for h in hits if h["name"] != skill.name][:limit]

    def diff(self, a: str, b: str | None = None) -> dict[str, Any]:
        name_a, ver_a = self.resolve(a)
        if b is None:
            versions = self.versions(name_a)
            if "@" not in a:
                if len(versions) < 2:
                    raise SkillError("%s has only one version (%s)" % (name_a, versions[0]))
                ver_a, ver_b = versions[-2], versions[-1]
            else:
                idx = versions.index(ver_a)
                if idx == 0:
                    raise SkillError("%s@%s is the first version; nothing to compare" % (name_a, ver_a))
                ver_a, ver_b = versions[idx - 1], ver_a
            name_b = name_a
        else:
            if "@" not in b and b.strip().lstrip("v")[:1].isdigit():
                b = "%s@%s" % (name_a, b)
            name_b, ver_b = self.resolve(b)
        sa = self.get("%s@%s" % (name_a, ver_a))
        sb = self.get("%s@%s" % (name_b, ver_b))
        fields = {}
        for f in ("name", "description", "version", "tags", "extra"):
            if getattr(sa, f) != getattr(sb, f):
                fields[f] = {"from": getattr(sa, f), "to": getattr(sb, f)}
        if sa.body != sb.body:
            fields["body"] = {"from_lines": len(sa.body.splitlines()), "to_lines": len(sb.body.splitlines())}
        added = sorted(set(sb.files) - set(sa.files))
        removed = sorted(set(sa.files) - set(sb.files))
        changed = sorted(p for p in set(sa.files) & set(sb.files) if sa.files[p] != sb.files[p])
        left = {"SKILL.md": sa.to_skill_md()}
        right = {"SKILL.md": sb.to_skill_md()}
        for path, data in sa.files.items():
            left[path] = _text_or_none(data)
        for path, data in sb.files.items():
            right[path] = _text_or_none(data)
        patch_parts = []
        for path in ["SKILL.md"] + sorted((set(left) | set(right)) - {"SKILL.md"}):
            lt, rt = left.get(path), right.get(path)
            raw_a = sa.files.get(path) if path != "SKILL.md" else None
            raw_b = sb.files.get(path) if path != "SKILL.md" else None
            if lt == rt and raw_a == raw_b:
                continue
            if (path in left and lt is None) or (path in right and rt is None):
                patch_parts.append("Binary file %s differs\n" % path)
                continue
            la = (lt or "").splitlines(keepends=True)
            lb = (rt or "").splitlines(keepends=True)
            la = [x if x.endswith("\n") else x + "\n" for x in la]
            lb = [x if x.endswith("\n") else x + "\n" for x in lb]
            patch_parts.append("".join(difflib.unified_diff(
                la, lb, "%s@%s/%s" % (name_a, ver_a, path), "%s@%s/%s" % (name_b, ver_b, path))))
        patch = "".join(patch_parts)
        stats = {"added_lines": 0, "removed_lines": 0}
        for line in patch.splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                stats["added_lines"] += 1
            elif line.startswith("-") and not line.startswith("---"):
                stats["removed_lines"] += 1
        return {
            "from": "%s@%s" % (name_a, ver_a), "to": "%s@%s" % (name_b, ver_b),
            "fields": fields, "files": {"added": added, "removed": removed, "changed": changed},
            "patch": patch, "stats": stats, "identical": not patch,
        }

    # --- install / pin ------------------------------------------------------------
    @staticmethod
    def read_lock(target: Path | str) -> dict[str, Any]:
        path = Path(target) / LOCK_NAME
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        return {"lockVersion": 1, "skills": {}}

    @staticmethod
    def write_lock(target: Path | str, data: dict[str, Any]) -> Path:
        path = Path(target) / LOCK_NAME
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def install(self, spec: str, target: Path | str, fmt: str = "claude", lock: bool = True) -> dict[str, Any]:
        target = Path(target)
        current = self.read_lock(target)
        name = spec.partition("@")[0]
        pinned = current["skills"].get(name, {})
        if "@" not in spec and pinned.get("pinned"):
            spec = "%s@%s" % (name, pinned["version"])
        name, version = self.resolve(spec)
        skill = self.get("%s@%s" % (name, version))
        from . import quarantine as qq
        qq.guard(skill.name, skill.to_skill_md(), "install", None, self.home)
        conv = formats.export(skill, fmt)
        written = conv.write(target)
        if lock:
            current["skills"][name] = {"version": version, "format": conv.format, "sha256": skill.fingerprint(),
                                       "pinned": bool(pinned.get("pinned"))}
            self.write_lock(target, current)
        return {
            "name": name, "version": version, "format": conv.format, "target": str(target),
            "written": sorted(p.relative_to(target).as_posix() for p in written),
            "warnings": conv.warnings, "pinned": bool(pinned.get("pinned")),
        }

    def pin(self, spec: str, target: Path | str, fmt: str = "claude") -> dict[str, Any]:
        name, version = self.resolve(spec)
        key = formats.get_format(fmt).key
        current = self.read_lock(target)
        current["skills"][name] = {"version": version, "format": key, "pinned": True,
                                   "sha256": self.get("%s@%s" % (name, version)).fingerprint()}
        path = self.write_lock(target, current)
        return {"name": name, "version": version, "format": key, "lock": str(path)}

    def install_locked(self, target: Path | str) -> list[dict[str, Any]]:
        current = self.read_lock(target)
        if not current["skills"]:
            raise SkillError("no %s with skills in %s" % (LOCK_NAME, target))
        out = []
        for name, entry in sorted(current["skills"].items()):
            out.append(self.install("%s@%s" % (name, entry["version"]), target, entry.get("format", "claude")))
        return out


def _snippet(body: str, query: list[str]) -> str:
    for line in body.splitlines():
        stripped = line.strip().lstrip("#>-* ").strip()
        if stripped and any(t in stripped.lower() for t in query):
            return stripped[:160]
    for line in body.splitlines():
        stripped = line.strip().lstrip("#>-* ").strip()
        if stripped:
            return stripped[:160]
    return ""
