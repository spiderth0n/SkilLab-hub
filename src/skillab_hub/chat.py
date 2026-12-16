"""Conversational mode: plain-language requests -> Hub actions, with numbered suggestions.

A rule-based parser handles everything offline. When an LLM is configured
(see llm.py), it is asked only for lines the rules do not understand.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from .core import Hub
from .formats import FORMATS
from .llm import LLMClient, llm_from_env
from .model import SkillError
from .suggest import S

FORMAT_WORDS: list[tuple[str, str]] = [
    (r"cursor", "cursor"), (r"windsurf", "windsurf"), (r"cline", "cline"), (r"continue", "continue"),
    (r"codex", "codex"), (r"gemini", "gemini"), (r"agents\.?md|agents file", "agents_md"),
    (r"open ?ai|gpts?|assistants?|chatgpt", "openai"), (r"mcp", "mcp"), (r"grok", "grokbot"),
    (r"claude|anthropic|skill\.md|skill folder", "claude"),
]
HELP = (
    "Try: 'find me a skill for PDFs', 'show pdf-tools', 'convert this to cursor rules', "
    "'what changed in 1.1?', 'lint it', 'install pdf-tools into skills', 'bump it to minor', "
    "'which formats?', or a number to pick a suggestion. 'quit' leaves."
)


@dataclass
class Intent:
    action: str
    args: dict[str, Any] = field(default_factory=dict)
    source: str = "rules"


def find_format(text: str) -> str | None:
    for pattern, key in FORMAT_WORDS:
        if re.search(r"(?<![a-z])(?:%s)(?![a-z])" % pattern, text, re.I):
            return key
    return None


def find_skill(text: str, names: list[str]) -> str | None:
    low = text.lower()
    for name in sorted(names, key=len, reverse=True):
        if re.search(r"(?<![a-z0-9-])%s(?![a-z0-9-])" % re.escape(name), low):
            return name
    words = set(re.findall(r"[a-z0-9]+", low))
    for name in sorted(names, key=len, reverse=True):
        parts = name.split("-")
        if len(parts) > 1 and all(p in words for p in parts):
            return name
    return None


def _clean_query(text: str) -> str:
    q = text.strip()
    q = re.sub(r"^(?:me|us)\b\s*", "", q)
    q = re.sub(r"^(?:a|an|some|any|good|the)\b\s*", "", q)
    q = re.sub(r"^(?:good\s+)?skills?\b\s*", "", q)
    q = re.sub(r"^(?:for|about|to|that|which|on|with|handling|dealing with|around)\b\s*", "", q)
    q = re.sub(r"\s*\b(?:please|thanks)\b\s*$", "", q)
    return q.strip(" ?.!")


def parse_intent(text: str, names: list[str] | None = None) -> Intent:
    names = names or []
    raw = text.strip()
    low = raw.lower().strip().rstrip("?!. ")
    if not low:
        return Intent("help")
    if re.fullmatch(r"\d+", low):
        return Intent("pick", {"index": int(low)})
    if re.fullmatch(r"(quit|exit|bye|goodbye|q|:q)", low):
        return Intent("quit")
    if re.fullmatch(r"(help|\?|menu|commands)", low) or "what can you do" in low:
        return Intent("help")
    skill = find_skill(low, names)
    versions = re.findall(r"(?<![\w.])v?(\d+\.\d+(?:\.\d+)?)(?![\w.])", low)
    if re.search(r"\b(formats?|targets?|platforms?)\b", low) and not re.search(r"\b(convert|export|install)\b", low):
        return Intent("formats")
    match = re.search(r"\b(convert|export|turn|translate|port|make|save)\b(.*?)\b(?:to|into|as|for)\b(.+)$", low)
    if match and find_format(match.group(3)):
        return Intent("convert", {"skill": skill, "to": find_format(match.group(3))})
    if re.search(r"what.?s? changed|what.?s new|what is new|\bdiff\b|difference|compare|changes? (in|between|since)", low):
        return Intent("diff", {"skill": skill, "versions": versions})
    if re.search(r"\bbump\b|new (major|minor|patch) version", low):
        part = next((p for p in ("major", "minor", "patch") if p in low), "patch")
        return Intent("bump", {"skill": skill, "part": part})
    if re.search(r"\binstall\b", low):
        target = re.search(r"\b(?:into|in|to)\s+([^\s]+)", raw, re.I)
        dest = target.group(1) if target and not find_format(target.group(1)) else "skills"
        return Intent("install", {"skill": skill, "version": versions[0] if versions else None,
                                  "target": dest, "to": find_format(low.replace(skill or "", "")) or "claude"})
    if re.search(r"\b(lint|validate|check|review|audit)\b", low):
        return Intent("lint", {"skill": skill})
    if re.search(r"\b(versions?|history|changelog|releases)\b", low):
        return Intent("versions", {"skill": skill})
    if re.search(r"\b(list|show all|all skills|what skills|which skills|everything)\b", low) \
            and not re.search(r"\b(find|search|for)\b", low):
        return Intent("list")
    if skill and re.search(r"\b(show|open|tell me about|describe|details|about|what is|what's|explain)\b", low):
        return Intent("show", {"skill": skill})
    match = re.search(r"\b(?:find|search(?: for)?|look(?:ing)? for|need|want|got|any|is there|are there|"
                      r"recommend|suggest)\b(.*)$", low)
    if match:
        query = _clean_query(match.group(1))
        return Intent("search", {"query": query or low})
    if skill:
        return Intent("show", {"skill": skill})
    return Intent("unknown", {"text": raw})


class ChatSession:
    """Keeps the current skill and the last suggestions so 'this', 'it' and '2' work."""

    def __init__(self, hub: Hub, llm: LLMClient | None | bool = None) -> None:
        self.hub = hub
        self.llm = llm_from_env() if llm is None else (llm or None)
        self.current: str | None = None
        self.last_suggestions: list[dict[str, Any]] = []

    def greeting(self) -> dict[str, Any]:
        count = len(self.hub.registry.names())
        reply = "SkilLab hub chat. %d skill%s in the library. %s" % (count, "" if count == 1 else "s", HELP)
        sugg = [S("list all skills", "skillab-hub list", "list"),
                S("which formats can I convert to?", "skillab-hub formats", "formats")]
        self.last_suggestions = sugg
        return {"reply": reply, "intent": None, "result": None, "suggestions": sugg}

    def ask(self, text: str) -> dict[str, Any]:
        names = self.hub.registry.names()
        intent = parse_intent(text, names)
        note = ""
        if intent.action == "pick":
            idx = intent.args["index"]
            chosen = self.last_suggestions[idx - 1] if 0 < idx <= len(self.last_suggestions) else None
            if not chosen:
                return self._reply("There is no option %d." % idx, None, intent, self.last_suggestions)
            if not chosen.get("intent"):
                cmd = chosen.get("command")
                return self._reply("That one is a shell step: %s" % (cmd or chosen["text"]), None, intent,
                                   self.last_suggestions)
            intent = Intent(chosen["intent"]["action"], dict(chosen["intent"]["args"]), "suggestion")
        if intent.action == "unknown" and self.llm:
            guessed = self.llm.intent(text, names)
            if guessed:
                intent = Intent(guessed["action"], guessed["args"], "llm")
        if intent.action == "unknown":
            note = "I wasn't sure what you meant, so I searched for it. "
            intent = Intent("search", {"query": text.strip()}, "fallback")
        if intent.action == "quit":
            return self._reply("Bye.", None, intent, [])
        if intent.action == "help":
            return self._reply(HELP, None, intent, self.greeting()["suggestions"])
        try:
            reply, result = self._run(intent)
        except SkillError as exc:
            return self._reply("Hmm: %s" % exc, None, intent,
                               [S("list all skills", "skillab-hub list", "list")])
        sugg = (result or {}).get("suggestions", [])
        return self._reply(note + reply, result, intent, sugg)

    def _reply(self, reply: str, result: Any, intent: Intent, sugg: list[dict[str, Any]]) -> dict[str, Any]:
        self.last_suggestions = sugg
        return {"reply": reply, "intent": asdict(intent), "result": result, "suggestions": sugg}

    def _skill(self, args: dict[str, Any]) -> str:
        name = args.get("skill") or self.current
        if not name:
            raise SkillError("which skill? Name one, e.g. 'show pdf-tools'.")
        self.current = name.partition("@")[0]
        return name

    def _run(self, intent: Intent) -> tuple[str, dict[str, Any]]:
        a, hub = intent.args, self.hub
        if intent.action == "search":
            res = hub.search(a.get("query", ""))
            hits = res["results"]
            if not hits:
                return "No skills match '%s'." % a.get("query", ""), res
            self.current = hits[0]["name"]
            lines = ["- %s %s: %s" % (h["name"], h["version"], h["description"]) for h in hits[:5]]
            lead = "Closest matches" if hits[0].get("partial") else "Found %d" % len(hits)
            return "%s for '%s':\n%s" % (lead, a.get("query", ""), "\n".join(lines)), res
        if intent.action == "list":
            res = hub.list()
            if not res["skills"]:
                return "The library is empty.", res
            return "%d skills:\n%s" % (res["count"], "\n".join(
                "- %s %s" % (s["name"], s["version"]) for s in res["skills"])), res
        if intent.action == "formats":
            res = hub.formats()
            return "I can convert to: %s." % ", ".join("%s (%s)" % (f["key"], f["label"]) for f in res["formats"]), res
        if intent.action == "show":
            res = hub.show(self._skill(a))
            s = res["skill"]
            tags = (" Tags: %s." % ", ".join(s["tags"])) if s["tags"] else ""
            lint = " Lint: %d issue(s)." % len(res["lint"]) if res["lint"] else " Lint: clean."
            return "%s %s - %s%s Versions: %s.%s" % (s["name"], s["version"], s["description"], tags,
                                                     ", ".join(res["versions"]), lint), res
        if intent.action == "convert":
            to = a.get("to") or "claude"
            res = hub.convert(self._skill(a), to)
            text = res["files"][res["main"]].get("text", "(binary)")
            preview = "\n".join(text.splitlines()[:12])
            warn = ("\nHeads-up: " + " ".join(res["warnings"][:2])) if res["warnings"] else ""
            extra = len(res["files"]) - 1
            more = " (+%d more file%s)" % (extra, "" if extra == 1 else "s") if extra else ""
            return "Converted %s to %s: %s%s\n%s%s" % (res["skill"], FORMATS[to].label, res["main"], more,
                                                      preview, warn), res
        if intent.action == "diff":
            name = self._skill(a).partition("@")[0]
            versions = a.get("versions") or []
            if len(versions) >= 2:
                res = hub.diff("%s@%s" % (name, versions[0]), "%s@%s" % (name, versions[1]))
            elif len(versions) == 1:
                res = hub.diff("%s@%s" % (name, versions[0]))
            else:
                res = hub.diff(name)
            if res["identical"]:
                return "%s and %s are identical." % (res["from"], res["to"]), res
            changes = list(res["fields"])
            files = res["files"]
            for key in ("added", "removed", "changed"):
                if files[key]:
                    changes.append("files %s: %s" % (key, ", ".join(files[key])))
            preview = "\n".join(res["patch"].splitlines()[:24])
            return "%s -> %s. Changed: %s (+%d/-%d lines).\n%s" % (
                res["from"], res["to"], "; ".join(changes) or "content", res["stats"]["added_lines"],
                res["stats"]["removed_lines"], preview), res
        if intent.action == "lint":
            res = hub.lint(self._skill(a))
            if not res["issues"]:
                return "%s is clean." % res["skill"], res
            lines = ["- %s %s: %s" % (i["code"], i["severity"], i["message"]) for i in res["issues"]]
            rewrite = ("\nSuggested description: %s" % res["suggested_description"]) if res["suggested_description"] else ""
            return "%s has %d issue(s):\n%s%s" % (res["skill"], len(res["issues"]), "\n".join(lines), rewrite), res
        if intent.action == "versions":
            res = hub.versions(self._skill(a))
            return "%s versions:\n%s" % (res["name"], "\n".join(
                "- %s (%s) %s" % (c["version"], c["added"], c["message"]) for c in res["changelog"])), res
        if intent.action == "install":
            name = self._skill(a).partition("@")[0]
            spec = "%s@%s" % (name, a["version"]) if a.get("version") else name
            res = hub.install(spec, a.get("target") or "skills", a.get("to") or "claude")
            return "Installed %s@%s as %s into %s (%d files)." % (res["name"], res["version"], res["format"],
                                                                 res["target"], len(res["written"])), res
        if intent.action == "bump":
            res = hub.bump(self._skill(a).partition("@")[0], a.get("part") or "patch")
            info = res["added"][0]
            return "Bumped %s from %s to %s." % (info["name"], info["previous"], info["version"]), res
        raise SkillError("I can't do '%s' yet. %s" % (intent.action, HELP))
