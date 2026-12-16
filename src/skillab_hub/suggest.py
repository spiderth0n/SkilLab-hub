"""Next-step suggestions returned after every command (CLI, API and MCP alike).

Each suggestion is a dict with a human 'text', the equivalent CLI 'command', and an
'intent' the chat mode (and the PWA chips) can run directly.
"""

from __future__ import annotations

from typing import Any

from .formats import FORMATS
from .lint import DESCRIPTION_CODES, Issue, suggest_description
from .model import Skill, bump_version

EXPORT_ORDER = ["gemini", "cursor", "codex", "claude", "windsurf", "continue", "openai", "mcp", "cline"]
MAX = 4


def S(text: str, command: str | None = None, action: str | None = None, **args: Any) -> dict[str, Any]:
    return {"text": text, "command": command, "intent": {"action": action, "args": args} if action else None}


def _label(key: str) -> str:
    return FORMATS[key].label


def export_options(name: str, skip: set[str] | None = None, n: int = 2) -> list[dict[str, Any]]:
    skip = skip or set()
    out = []
    for key in EXPORT_ORDER:
        if key in skip:
            continue
        out.append(S("also export %s to %s" % (name, _label(key)),
                     "skillab-hub convert %s --to %s --out ." % (name, key), "convert", skill=name, to=key))
        if len(out) >= n:
            break
    return out


def lint_suggestions(skill: Skill, issues: list[Issue]) -> list[dict[str, Any]]:
    out = []
    codes = {i.code for i in issues}
    if codes & DESCRIPTION_CODES:
        worst = next(i for i in issues if i.code in DESCRIPTION_CODES)
        rewrite = suggest_description(skill)
        out.append(S("lint: %s - suggested rewrite: \"%s\"" % (worst.message, rewrite)))
    for issue in issues:
        if issue.code in {"E006", "W105", "E004", "E005"}:
            out.append(S("fix %s: %s" % (issue.code, issue.message) + (" (%s)" % issue.hint if issue.hint else "")))
    return out


def for_search(query: str, results: list[dict[str, Any]], total: int) -> list[dict[str, Any]]:
    if not results:
        out = [S("no match for '%s' - list all %d skills" % (query, total), "skillab-hub list", "list")]
        words = query.split()
        if len(words) > 1:
            out.append(S("try a broader search: '%s'" % words[-1], "skillab-hub search %s" % words[-1], "search",
                         query=words[-1]))
        return out
    top = results[0]["name"]
    out = [S("show %s" % top, "skillab-hub show %s" % top, "show", skill=top)]
    if len(results) > 1:
        out.append(S("%d similar skills exist: %s" % (len(results) - 1, ", ".join(r["name"] for r in results[1:4])),
                     "skillab-hub show %s" % results[1]["name"], "show", skill=results[1]["name"]))
    out.append(S("install %s into ./skills" % top, "skillab-hub install %s --target skills" % top, "install",
                 skill=top, target="skills", to="claude"))
    out.extend(export_options(top, n=1))
    return out[:MAX]


def for_list(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not items:
        return [S("add your first skill: skillab-hub add ./my-skill", "skillab-hub add ./my-skill"),
                S("create one with the wizard", "skillab-hub new")]
    tags = sorted({t for i in items for t in i.get("tags", [])})
    out = [S("show %s" % items[0]["name"], "skillab-hub show %s" % items[0]["name"], "show", skill=items[0]["name"])]
    if tags:
        out.append(S("search by tag '%s'" % tags[0], "skillab-hub search %s" % tags[0], "search", query=tags[0]))
    multi = [i for i in items if len(i.get("versions", [])) > 1]
    if multi:
        v = multi[0]["versions"]
        out.append(S("what changed in %s %s?" % (multi[0]["name"], v[-1]),
                     "skillab-hub diff %s@%s %s@%s" % (multi[0]["name"], v[-2], multi[0]["name"], v[-1]),
                     "diff", skill=multi[0]["name"], versions=[v[-2], v[-1]]))
    return out[:MAX]


def for_show(skill: Skill, versions: list[str], issues: list[Issue], similar: list[str]) -> list[dict[str, Any]]:
    out = lint_suggestions(skill, issues)[:1]
    if len(versions) > 1:
        out.append(S("what changed in %s?" % versions[-1],
                     "skillab-hub diff %s@%s %s@%s" % (skill.name, versions[-2], skill.name, versions[-1]),
                     "diff", skill=skill.name, versions=[versions[-2], versions[-1]]))
    out.extend(export_options(skill.name, n=1))
    out.append(S("install %s into ./skills" % skill.name, "skillab-hub install %s --target skills" % skill.name,
                 "install", skill=skill.name, target="skills", to="claude"))
    if similar:
        out.append(S("%d similar skill%s: %s" % (len(similar), "s" if len(similar) > 1 else "", ", ".join(similar)),
                     "skillab-hub show %s" % similar[0], "show", skill=similar[0]))
    return out[:MAX]


def for_add(skill: Skill, version: str, previous: str | None, issues: list[Issue],
            similar: list[str]) -> list[dict[str, Any]]:
    out = lint_suggestions(skill, issues)[:1]
    if previous:
        out.append(S("what changed since %s?" % previous,
                     "skillab-hub diff %s@%s %s@%s" % (skill.name, previous, skill.name, version), "diff",
                     skill=skill.name, versions=[previous, version]))
    else:
        nxt = bump_version(version, "minor")
        out.append(S("bump to %s when you next edit it?" % nxt, "skillab-hub add PATH --bump minor"))
    out.extend(export_options(skill.name, n=1))
    if similar:
        out.append(S("%d similar skill%s exist: %s" % (len(similar), "s" if len(similar) > 1 else "",
                                                     ", ".join(similar)),
                     "skillab-hub show %s" % similar[0], "show", skill=similar[0]))
    return out[:MAX]


def for_convert(name: str, to: str, warnings: list[str], lossy: list[str], wrote: bool,
                in_registry: bool) -> list[dict[str, Any]]:
    out = export_options(name, skip={to}, n=1) if in_registry else []
    if lossy:
        out.insert(0, S("keep a lossless copy: export %s as a Claude skill folder" % name,
                        "skillab-hub convert %s --to claude --out ." % name, "convert", skill=name, to="claude"))
    elif warnings and to != "claude":
        out.append(S("%d caveat%s for %s - see warnings" % (len(warnings), "s" if len(warnings) > 1 else "",
                                                         _label(to))))
    if not wrote:
        out.append(S("write the files: skillab-hub convert %s --to %s --out ." % (name, to),
                     "skillab-hub convert %s --to %s --out ." % (name, to)))
    if in_registry:
        out.append(S("test it with SkilLab-test: skillab-hub install %s --target bench" % name,
                     "skillab-hub install %s --target bench" % name))
    return out[:MAX]


def for_lint(skill: Skill | None, issues: list[Issue], in_registry: bool) -> list[dict[str, Any]]:
    if skill is None:
        return [S("create a skill with the wizard", "skillab-hub new")]
    out = lint_suggestions(skill, issues)
    if not issues:
        out.append(S("clean - add it to the library" if not in_registry else "clean - export %s" % skill.name,
                     "skillab-hub add PATH" if not in_registry else "skillab-hub convert %s --to gemini" % skill.name))
    if in_registry and issues:
        out.append(S("after fixing, bump to %s" % bump_version(skill.version, "patch"),
                     "skillab-hub add PATH --bump patch"))
    return out[:MAX]


def for_diff(name: str, versions: list[str], to_version: str) -> list[dict[str, Any]]:
    out = [S("install %s@%s" % (name, to_version), "skillab-hub install %s@%s --target skills" % (name, to_version),
             "install", skill=name, version=to_version, target="skills", to="claude"),
           S("show the changelog of %s" % name, "skillab-hub versions %s" % name, "versions", skill=name)]
    if versions and versions[-1] != to_version:
        out.append(S("compare with the latest (%s)" % versions[-1],
                     "skillab-hub diff %s@%s %s@%s" % (name, to_version, name, versions[-1]), "diff",
                     skill=name, versions=[to_version, versions[-1]]))
    return out


def for_versions(name: str, versions: list[str]) -> list[dict[str, Any]]:
    out = []
    if len(versions) > 1:
        out.append(S("what changed in %s?" % versions[-1],
                     "skillab-hub diff %s@%s %s@%s" % (name, versions[-2], name, versions[-1]), "diff",
                     skill=name, versions=[versions[-2], versions[-1]]))
    out.append(S("pin %s@%s in a project" % (name, versions[-1]),
                 "skillab-hub pin %s@%s --target ." % (name, versions[-1])))
    out.append(S("bump to %s?" % bump_version(versions[-1], "minor"), "skillab-hub bump %s --part minor" % name,
                 "bump", skill=name, part="minor"))
    return out


def for_install(name: str, fmt: str, target: str) -> list[dict[str, Any]]:
    out = [S("pin this version so later installs stay on it", "skillab-hub pin %s --target %s --to %s" % (name, target, fmt))]
    out.extend(export_options(name, skip={fmt}, n=1))
    out.append(S("run it in SkilLab-test against your test prompts", "see https://github.com/spiderth0n/SkilLab-test"))
    return out


def for_formats() -> list[dict[str, Any]]:
    return [S("convert a skill to Cursor rules", "skillab-hub convert NAME --to cursor"),
            S("list skills in the library", "skillab-hub list", "list")]
