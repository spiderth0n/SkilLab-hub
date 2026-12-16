"""Static PWA builder: browse, search, convert-preview and diff the library offline."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

from . import __version__, formats
from . import suggest as sg
from .core import Hub
from .icons import SVG, make_png
from .lint import DESCRIPTION_CODES, lint_skill, suggest_description

WEB_FILES = ["index.html", "app.js", "style.css"]


def _manifest(title: str) -> dict[str, Any]:
    return {
        "name": title, "short_name": "SkilLab", "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": "#f8fafc", "theme_color": "#0f766e",
        "description": "Browse, search, convert and diff AI agent skills.",
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            {"src": "icon.svg", "sizes": "any", "type": "image/svg+xml"},
        ],
    }


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def build_site(hub: Hub, out: Path | str, title: str = "SkilLab hub") -> dict[str, Any]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    web = resources.files("skillab_hub").joinpath("web")
    for name in WEB_FILES:
        _write(out / name, web.joinpath(name).read_text(encoding="utf-8").replace("{{TITLE}}", title))
    _write(out / "manifest.webmanifest", json.dumps(_manifest(title), indent=2))
    _write(out / "icon.svg", SVG)
    (out / "icon-192.png").write_bytes(make_png(192))
    (out / "icon-512.png").write_bytes(make_png(512))
    _write(out / ".nojekyll", "")

    reg = hub.registry
    summaries = reg.summaries()
    data_files = ["data/index.json"]
    index_skills = []
    tags: set[str] = set()
    for summary in summaries:
        name = summary["name"]
        versions_out = []
        for version in summary["versions"]:
            skill = reg.get("%s@%s" % (name, version))
            issues = lint_skill(skill)
            meta = reg.meta(name, version)
            versions_out.append({
                "version": version, "description": skill.description, "tags": skill.tags, "body": skill.body,
                "added": meta.get("added", ""), "message": meta.get("message", ""),
                "files": [{"path": p, "size": len(b), "executable": p in skill.executable}
                          for p, b in sorted(skill.files.items())],
                "lint": [i.to_dict() for i in issues],
                "suggested_description": suggest_description(skill)
                if {i.code for i in issues} & DESCRIPTION_CODES else None,
            })
        latest = reg.get(name)
        exports = {}
        for key, fmt in formats.FORMATS.items():
            conv = formats.export(latest, key)
            exports[key] = {"label": fmt.label, "main": conv.main, "text": conv.text(),
                            "files": sorted(conv.files), "warnings": conv.warnings}
        diffs = {}
        vs = summary["versions"]
        for a, b in zip(vs, vs[1:], strict=False):
            d = reg.diff("%s@%s" % (name, a), "%s@%s" % (name, b))
            diffs["%s..%s" % (a, b)] = {k: d[k] for k in ("from", "to", "fields", "files", "patch", "stats")}
        if len(vs) > 2:
            d = reg.diff("%s@%s" % (name, vs[0]), "%s@%s" % (name, vs[-1]))
            diffs["%s..%s" % (vs[0], vs[-1])] = {k: d[k] for k in ("from", "to", "fields", "files", "patch", "stats")}
        issues = lint_skill(latest)
        similar = reg.similar(latest)
        doc = {"name": name, "versions": versions_out, "exports": exports, "diffs": diffs, "similar": similar,
               "suggestions": sg.for_show(latest, vs, issues, similar)}
        _write(out / "data" / "skills" / ("%s.json" % name), json.dumps(doc, ensure_ascii=False))
        data_files.append("data/skills/%s.json" % name)
        tags.update(latest.tags)
        index_skills.append({**summary, "text": latest.body[:4000], "lint": len(issues)})
    index = {
        "title": title, "generator": "skillab-hub %s" % __version__,
        "generated": _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "skills": index_skills, "tags": sorted(tags),
        "formats": [f.info() for f in formats.FORMATS.values()],
        "suggestions": sg.for_list(summaries),
    }
    _write(out / "data" / "index.json", json.dumps(index, ensure_ascii=False))

    assets = ["./", "index.html", "app.js", "style.css", "manifest.webmanifest", "icon.svg", "icon-192.png",
              "icon-512.png"] + data_files
    digest = hashlib.sha256()
    for rel in assets[1:]:
        digest.update((out / rel).read_bytes())
    sw = web.joinpath("sw.js").read_text(encoding="utf-8")
    sw = sw.replace("__VERSION__", digest.hexdigest()[:12]).replace("__ASSETS__", json.dumps(assets))
    _write(out / "sw.js", sw)
    return {"out": str(out), "skills": len(index_skills), "files": len(assets) + 2,
            "suggestions": [sg.S("serve it locally: python -m http.server -d %s 8080" % out),
                            sg.S("deploy with the included GitHub Pages workflow")]}


def build_examples_site(examples: Path | str, out: Path | str, title: str = "SkilLab hub") -> dict[str, Any]:
    """Load an examples folder into a throwaway registry and build the site from it."""
    with tempfile.TemporaryDirectory(prefix="skillab-site-") as tmp:
        hub = Hub(tmp)
        hub.add(Path(examples))
        return build_site(hub, out, title)
