"""Small local HTTP/JSON API (stdlib only) + OpenAPI spec + streamable-HTTP MCP endpoint.

Binds to 127.0.0.1 by default. Pass a token to require 'Authorization: Bearer <token>'.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .chat import ChatSession
from .core import Hub, inline_source
from .formats import FORMATS
from .mcp_server import Server as McpServer
from .model import SkillError

FORMAT_ENUM = sorted(FORMATS)


def _ref(name: str) -> dict[str, str]:
    return {"$ref": "#/components/schemas/%s" % name}


def _json_body(schema: dict[str, Any]) -> dict[str, Any]:
    return {"required": True, "content": {"application/json": {"schema": schema}}}


def _ok(desc: str = "Result with suggestions") -> dict[str, Any]:
    return {"200": {"description": desc, "content": {"application/json": {"schema": _ref("Result")}}},
            "400": {"description": "Error", "content": {"application/json": {"schema": _ref("Error")}}}}


def _q(name: str, required: bool = False, desc: str = "") -> dict[str, Any]:
    return {"name": name, "in": "query", "required": required, "schema": {"type": "string"}, "description": desc}


def openapi_spec(server_url: str = "http://127.0.0.1:8765") -> dict[str, Any]:
    source_props = {
        "source": {"type": "string", "description": "Registry name[@version] or a local path on the server."},
        "skill_md": {"type": "string", "description": "Inline SKILL.md text (instead of source)."},
        "files": {"type": "object", "description": "Inline files: path -> text or {base64}."},
    }
    return {
        "openapi": "3.1.0",
        "info": {"title": "SkilLab hub API", "version": __version__,
                 "description": "Search, convert, lint, version and install AI agent skills. Every response "
                                "includes a 'suggestions' list of next steps."},
        "servers": [{"url": server_url}],
        "components": {
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
            "schemas": {
                "Suggestion": {"type": "object", "properties": {
                    "text": {"type": "string"}, "command": {"type": ["string", "null"]},
                    "intent": {"type": ["object", "null"]}}},
                "Result": {"type": "object", "additionalProperties": True, "properties": {
                    "suggestions": {"type": "array", "items": _ref("Suggestion")}}},
                "Error": {"type": "object", "properties": {"error": {"type": "string"},
                                                           "suggestions": {"type": "array"}}},
            },
        },
        "security": [{}, {"bearer": []}],
        "paths": {
            "/health": {"get": {"operationId": "health", "summary": "Liveness check", "responses": _ok()}},
            "/formats": {"get": {"operationId": "listFormats", "summary": "Supported formats", "responses": _ok()}},
            "/skills": {
                "get": {"operationId": "listSkills", "summary": "List skills", "parameters": [_q("tag")],
                        "responses": _ok()},
                "post": {"operationId": "addSkill", "summary": "Add a skill (path on the server or inline SKILL.md)",
                         "requestBody": _json_body({"type": "object", "properties": {
                             **source_props, "version": {"type": "string"},
                             "bump": {"type": "string", "enum": ["major", "minor", "patch"]},
                             "message": {"type": "string"}}}), "responses": _ok()},
            },
            "/search": {"get": {"operationId": "searchSkills", "summary": "Full-text search",
                                "parameters": [_q("q", True, "Query"), _q("tag"), _q("limit")], "responses": _ok()}},
            "/skills/{name}": {"get": {"operationId": "getSkill", "summary": "One skill (name or name@version)",
                                       "parameters": [{"name": "name", "in": "path", "required": True,
                                                       "schema": {"type": "string"}},
                                                      _q("include_files", desc="true to include file contents")],
                                       "responses": _ok()}},
            "/skills/{name}/versions": {"get": {"operationId": "skillVersions", "summary": "Versions and changelog",
                                                "parameters": [{"name": "name", "in": "path", "required": True,
                                                                "schema": {"type": "string"}}],
                                                "responses": _ok()}},
            "/diff": {"get": {"operationId": "diffSkill", "summary": "Diff two versions",
                              "parameters": [_q("from", True, "name@version"), _q("to", desc="name@version")],
                              "responses": _ok()}},
            "/convert": {"post": {"operationId": "convertSkill", "summary": "Convert to another agent format",
                                  "requestBody": _json_body({"type": "object", "required": ["to"], "properties": {
                                      **source_props, "to": {"type": "string", "enum": FORMAT_ENUM},
                                      "from": {"type": "string", "enum": FORMAT_ENUM},
                                      "out": {"type": "string", "description": "Folder on the server to write to."}}}),
                                  "responses": _ok()}},
            "/lint": {"post": {"operationId": "lintSkill", "summary": "Lint a skill",
                               "requestBody": _json_body({"type": "object", "properties": source_props}),
                               "responses": _ok()}},
            "/install": {"post": {"operationId": "installSkill", "summary": "Install name[@version] into a folder",
                                  "requestBody": _json_body({"type": "object", "required": ["spec"], "properties": {
                                      "spec": {"type": "string"}, "target": {"type": "string"},
                                      "to": {"type": "string", "enum": FORMAT_ENUM}}}), "responses": _ok()}},
            "/pin": {"post": {"operationId": "pinSkill", "summary": "Pin name@version in a folder's lock file",
                              "requestBody": _json_body({"type": "object", "required": ["spec"], "properties": {
                                  "spec": {"type": "string"}, "target": {"type": "string"},
                                  "to": {"type": "string", "enum": FORMAT_ENUM}}}), "responses": _ok()}},
            "/bump": {"post": {"operationId": "bumpSkill", "summary": "Copy the latest version as a new version",
                               "requestBody": _json_body({"type": "object", "required": ["name"], "properties": {
                                   "name": {"type": "string"},
                                   "part": {"type": "string", "enum": ["major", "minor", "patch"]},
                                   "message": {"type": "string"}}}), "responses": _ok()}},
            "/chat": {"post": {"operationId": "chat", "summary": "Plain-language request",
                               "requestBody": _json_body({"type": "object", "required": ["message"], "properties": {
                                   "message": {"type": "string"}, "session": {"type": "string"}}}),
                               "responses": _ok()}},
            "/mcp": {"post": {"operationId": "mcp", "summary": "MCP streamable-HTTP endpoint (JSON-RPC 2.0)",
                              "requestBody": _json_body({"type": "object"}),
                              "responses": {"200": {"description": "JSON-RPC response"},
                                            "202": {"description": "Notification accepted"}}}},
        },
    }


class Api:
    def __init__(self, hub: Hub, token: str | None = None, cors: bool = False) -> None:
        self.hub = hub
        self.token = token
        self.cors = cors
        self.sessions: dict[str, ChatSession] = {}
        self.mcp = McpServer(hub)
        self.lock = threading.Lock()

    def session(self, key: str) -> ChatSession:
        with self.lock:
            if key not in self.sessions:
                self.sessions[key] = ChatSession(self.hub)
            return self.sessions[key]

    # --- routing ------------------------------------------------------------
    def get(self, path: str, query: dict[str, str]) -> Any:
        hub = self.hub
        if path == "/health":
            return {"ok": True, "version": __version__, "skills": len(hub.registry.names()), "suggestions": []}
        if path == "/openapi.json":
            return openapi_spec()
        if path == "/formats":
            return hub.formats()
        if path == "/skills":
            return hub.list(query.get("tag"))
        if path == "/search":
            return hub.search(query.get("q", ""), query.get("tag"), int(query.get("limit") or 10))
        if path == "/diff":
            if not query.get("from"):
                raise SkillError("missing query parameter: from")
            return hub.diff(query["from"], query.get("to") or None)
        if path.startswith("/skills/"):
            rest = unquote(path[len("/skills/"):])
            if rest.endswith("/versions"):
                return hub.versions(rest[: -len("/versions")])
            return hub.get(rest, query.get("include_files", "").lower() in ("1", "true", "yes"))
        return None

    def post(self, path: str, body: dict[str, Any]) -> Any:
        hub = self.hub
        if path == "/chat":
            return self.session(str(body.get("session") or "default")).ask(_need(body, "message"))
        if path == "/install":
            return hub.install(_need(body, "spec"), body.get("target") or ".", body.get("to") or "claude")
        if path == "/pin":
            return hub.pin(_need(body, "spec"), body.get("target") or ".", body.get("to") or "claude")
        if path == "/bump":
            return hub.bump(_need(body, "name"), body.get("part") or "patch", body.get("message") or "")
        if path in ("/convert", "/lint", "/skills"):
            if body.get("skill_md"):
                skill, tmp = inline_source(body["skill_md"], body.get("files"))
                with tmp:
                    if path == "/convert":
                        return hub.convert(skill, _need(body, "to"), out=body.get("out"))
                    if path == "/lint":
                        return hub.lint(skill)
                    return hub.add(tmp.name + "/" + (skill.name or "skill"), body.get("version"), body.get("bump"),
                                   body.get("message") or "")
            source = _need(body, "source")
            if path == "/convert":
                return hub.convert(source, _need(body, "to"), body.get("from"), body.get("out"))
            if path == "/lint":
                return hub.lint(source)
            return hub.add(source, body.get("version"), body.get("bump"), body.get("message") or "")
        return None


def _need(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SkillError("missing required field: %s" % key)
    return value


def make_handler(api: Api) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "skillab-hub/" + __version__

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
            return

        def _send(self, status: int, payload: Any) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            if api.cors:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "authorization, content-type, mcp-session-id")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            if not api.token:
                return True
            return self.headers.get("Authorization", "") == "Bearer " + api.token

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._send(204 if api.cors else 405, {})

        def do_GET(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if url.path != "/health" and not self._authorized():
                return self._send(401, {"error": "missing or wrong bearer token", "suggestions": []})
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                with api.hub.lock:
                    result = api.get(url.path.rstrip("/") or "/", query)
            except SkillError as exc:
                return self._send(400, {"error": str(exc), "suggestions": _fallback()})
            if url.path == "/mcp":
                return self._send(405, {"error": "use POST for MCP streamable HTTP"})
            if result is None:
                return self._send(404, {"error": "not found: %s" % url.path, "suggestions": _fallback()})
            self._send(200, result)

        def do_POST(self) -> None:  # noqa: N802
            url = urlparse(self.path)
            if not self._authorized():
                return self._send(401, {"error": "missing or wrong bearer token", "suggestions": []})
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except ValueError:
                return self._send(400, {"error": "body must be JSON", "suggestions": []})
            if url.path == "/mcp":
                messages = body if isinstance(body, list) else [body]
                replies = [r for r in (api.mcp.handle(m) for m in messages) if r is not None]
                if not replies:
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                return self._send(200, replies if isinstance(body, list) else replies[0])
            if not isinstance(body, dict):
                return self._send(400, {"error": "body must be a JSON object", "suggestions": []})
            try:
                with api.hub.lock:
                    result = api.post(url.path.rstrip("/"), body)
            except (SkillError, ValueError, OSError) as exc:
                return self._send(400, {"error": str(exc), "suggestions": _fallback()})
            if result is None:
                return self._send(404, {"error": "not found: %s" % url.path, "suggestions": _fallback()})
            self._send(200, result)

    return Handler


def _fallback() -> list[dict[str, Any]]:
    return [{"text": "list skills", "command": "GET /skills", "intent": {"action": "list", "args": {}}},
            {"text": "see the API", "command": "GET /openapi.json", "intent": None}]


def make_server(hub: Hub, host: str = "127.0.0.1", port: int = 8765, token: str | None = None,
                cors: bool = False) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(Api(hub, token, cors)))
