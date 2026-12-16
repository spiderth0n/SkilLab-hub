"""MCP server (stdio, newline-delimited JSON-RPC 2.0) exposing the hub as tools.

The same handle() also serves the streamable-HTTP endpoint (POST /mcp) of api.py.
Every tool result carries 'suggestions' in its structuredContent and JSON text.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from typing import Any, TextIO

from . import __version__
from .chat import ChatSession
from .core import Hub, inline_source
from .formats import FORMATS
from .model import SkillError

PROTOCOL_VERSION = "2025-03-26"
FORMAT_ENUM = sorted(FORMATS)


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required or []}


TOOLS: list[dict[str, Any]] = [
    {"name": "search_skills", "description": "Full-text search of the skill library (name, description, body, tags).",
     "inputSchema": _obj({"query": {"type": "string", "description": "Words to search for."},
                          "tag": {"type": "string", "description": "Only skills with this tag."},
                          "limit": {"type": "integer", "description": "Max results.", "default": 10}}, ["query"])},
    {"name": "list_skills", "description": "List every skill in the library with its latest version.",
     "inputSchema": _obj({"tag": {"type": "string", "description": "Only skills with this tag."}})},
    {"name": "get_skill", "description": "Get one skill (name or name@version): SKILL.md, files, versions, lint.",
     "inputSchema": _obj({"name": {"type": "string", "description": "Skill name, optionally name@version."},
                          "include_files": {"type": "boolean", "description": "Include file contents.",
                                            "default": False}}, ["name"])},
    {"name": "convert_skill",
     "description": "Convert a skill to another agent's format. Returns the files and any lossy-field warnings.",
     "inputSchema": _obj({"source": {"type": "string", "description": "Registry name[@version] or a local path."},
                          "skill_md": {"type": "string", "description": "Inline SKILL.md text instead of source."},
                          "to": {"type": "string", "enum": FORMAT_ENUM, "description": "Target format."},
                          "from": {"type": "string", "enum": FORMAT_ENUM, "description": "Source format if a path."},
                          "out": {"type": "string", "description": "Optional folder to write the files to."}},
                         ["to"])},
    {"name": "lint_skill", "description": "Validate a skill: frontmatter, description quality, file references.",
     "inputSchema": _obj({"source": {"type": "string", "description": "Registry name[@version] or a local path."},
                          "skill_md": {"type": "string", "description": "Inline SKILL.md text."}})},
    {"name": "diff_skill", "description": "Diff two versions, e.g. from=pdf-tools@1.0.0 to=pdf-tools@1.1.0.",
     "inputSchema": _obj({"from": {"type": "string"}, "to": {"type": "string"}}, ["from"])},
    {"name": "install_skill", "description": "Install name[@version] into a folder in a given format and lock it.",
     "inputSchema": _obj({"spec": {"type": "string"}, "target": {"type": "string", "default": "."},
                          "to": {"type": "string", "enum": FORMAT_ENUM, "default": "claude"}}, ["spec"])},
    {"name": "chat", "description": "Plain-language request, e.g. 'find me a skill for PDFs' or "
                                    "'convert this to cursor rules'. Keeps context between calls.",
     "inputSchema": _obj({"message": {"type": "string"}}, ["message"])},
]


def _need(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SkillError("missing required string argument: %s" % key)
    return value


class Server:
    def __init__(self, hub: Hub) -> None:
        self.hub = hub
        self.chat = ChatSession(hub)
        self.handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "search_skills": lambda a: hub.search(_need(a, "query"), a.get("tag"), int(a.get("limit") or 10)),
            "list_skills": lambda a: hub.list(a.get("tag")),
            "get_skill": lambda a: hub.get(_need(a, "name"), bool(a.get("include_files"))),
            "convert_skill": self._convert,
            "lint_skill": self._lint,
            "diff_skill": lambda a: hub.diff(_need(a, "from"), a.get("to") or None),
            "install_skill": lambda a: hub.install(_need(a, "spec"), a.get("target") or ".", a.get("to") or "claude"),
            "chat": lambda a: self.chat.ask(_need(a, "message")),
        }

    def _convert(self, a: dict[str, Any]) -> dict[str, Any]:
        if a.get("skill_md"):
            skill, tmp = inline_source(a["skill_md"], a.get("files"))
            with tmp:
                return self.hub.convert(skill, _need(a, "to"), out=a.get("out"))
        return self.hub.convert(_need(a, "source"), _need(a, "to"), a.get("from"), a.get("out"))

    def _lint(self, a: dict[str, Any]) -> dict[str, Any]:
        if a.get("skill_md"):
            skill, tmp = inline_source(a["skill_md"], a.get("files"))
            with tmp:
                return self.hub.lint(skill)
        return self.hub.lint(_need(a, "source"))

    def handle(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or "method" not in message:
            return _error(None, -32600, "invalid request")
        method = message["method"]
        rid = message.get("id")
        notification = "id" not in message
        params = message.get("params") or {}
        if method == "initialize":
            result: dict[str, Any] = {
                "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "skillab-hub", "version": __version__},
                "instructions": "Search, inspect, lint, convert and install AI agent skills. Every result "
                                "includes 'suggestions' for sensible next steps.",
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = params.get("name")
            handler = self.handlers.get(name) if isinstance(name, str) else None
            if handler is None:
                return _error(rid, -32602, "unknown tool: %s" % name)
            try:
                with self.hub.lock:
                    payload = handler(params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                          "structuredContent": payload, "isError": False}
            except (SkillError, ValueError, TypeError, KeyError, OSError) as exc:
                payload = {"error": str(exc), "suggestions": [
                    {"text": "search the library", "command": "skillab-hub search QUERY",
                     "intent": {"action": "list", "args": {}}}]}
                result = {"content": [{"type": "text", "text": "error: %s" % exc}], "structuredContent": payload,
                          "isError": True}
        elif notification:
            return None
        else:
            return _error(rid, -32601, "method not found: %s" % method)
        if notification:
            return None
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def _error(rid: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def serve(hub: Hub, stdin: TextIO | None = None, stdout: TextIO | None = None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    server = Server(hub)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            response = server.handle(json.loads(line))
        except json.JSONDecodeError:
            response = _error(None, -32700, "parse error")
        if response is not None:
            try:
                stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                stdout.flush()
            except BrokenPipeError:
                return


def main() -> None:
    from .core import default_hub

    serve(default_hub())


if __name__ == "__main__":
    main()
