from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest
from conftest import EXAMPLES, ROOT

from skillab_hub.api import make_server, openapi_spec


@pytest.fixture
def api(loaded):
    servers = []

    def start(token=None, cors=False):
        srv = make_server(loaded, "127.0.0.1", 0, token, cors)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return "http://127.0.0.1:%d" % srv.server_address[1]
    yield start
    for srv in servers:
        srv.shutdown()
        srv.server_close()


def req(url, body=None, token=None, method=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    r = urllib.request.Request(url, data=data, headers=headers, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else None, dict(resp.headers)
    except urllib.error.HTTPError as err:
        raw = err.read()
        return err.code, json.loads(raw) if raw else None, dict(err.headers)


def test_get_routes(api):
    base = api()
    assert req(base + "/health")[1]["skills"] == 4
    for path in ["/skills", "/search?q=pdf", "/skills/pdf-tools", "/skills/pdf-tools%401.0.0",
                 "/skills/pdf-tools/versions", "/diff?from=pdf-tools@1.0.0&to=pdf-tools@1.1.0", "/formats"]:
        status, body, _ = req(base + path)
        assert status == 200, path
        assert "suggestions" in body, path
    assert req(base + "/skills/pdf-tools%401.0.0")[1]["skill"]["ref"] == "pdf-tools@1.0.0"
    assert req(base + "/search?q=csv&limit=1")[1]["results"][0]["name"] == "csv-analyzer"
    assert req(base + "/openapi.json")[1]["openapi"] == "3.1.0"


def test_post_routes(api, tmp_path):
    base = api()
    s, body, _ = req(base + "/convert", {"source": "pdf-tools", "to": "codex"})
    assert s == 200 and body["main"] == "AGENTS.md" and body["suggestions"]
    s, body, _ = req(base + "/lint", {"source": "misc-helper"})
    assert body["suggested_description"]
    s, body, _ = req(base + "/install", {"spec": "csv-analyzer", "target": str(tmp_path / "t"), "to": "cline"})
    assert s == 200 and (tmp_path / "t" / ".clinerules" / "csv-analyzer.md").is_file()
    s, body, _ = req(base + "/pin", {"spec": "pdf-tools@1.0.0", "target": str(tmp_path / "t")})
    assert body["version"] == "1.0.0"
    s, body, _ = req(base + "/bump", {"name": "csv-analyzer", "part": "minor"})
    assert body["added"][0]["version"] == "0.3.0"
    s, body, _ = req(base + "/skills", {"source": str(EXAMPLES / "pdf-tools"), "bump": "patch"})
    assert body["added"][0]["version"] == "1.1.1"


def test_inline_skill_md(api):
    base = api()
    md = "---\nname: inline-api\ndescription: Summarise logs. Use when the user pastes a log file.\n---\nRead the log, then summarise errors first."
    s, body, _ = req(base + "/convert", {"skill_md": md, "to": "mcp"})
    assert s == 200 and body["main"] == "inline-api-mcp/prompts.json"
    s, body, _ = req(base + "/lint", {"skill_md": md})
    assert body["ok"]
    s, body, _ = req(base + "/skills", {"skill_md": md, "files": {"notes.txt": "hello"}})
    assert body["added"][0]["name"] == "inline-api"
    assert req(base + "/skills/inline-api")[0] == 200


def test_chat_sessions(api):
    base = api()
    req(base + "/chat", {"message": "find csv", "session": "a"})
    s, body, _ = req(base + "/chat", {"message": "convert this to gemini", "session": "a"})
    assert body["result"]["skill"] == "csv-analyzer@0.2.0"
    s, body, _ = req(base + "/chat", {"message": "convert this to gemini", "session": "b"})
    assert "which skill" in body["reply"].lower()


def test_errors(api):
    base = api()
    s, body, _ = req(base + "/skills/nope")
    assert s == 400 and "unknown skill" in body["error"] and body["suggestions"]
    assert req(base + "/nothing")[0] == 404
    assert req(base + "/convert", {"to": "cursor"})[0] == 400
    assert req(base + "/nothing", {"x": 1})[0] == 404
    assert req(base + "/diff")[0] == 400
    r = urllib.request.Request(base + "/lint", data=b"not json", method="POST")
    try:
        urllib.request.urlopen(r, timeout=5)
    except urllib.error.HTTPError as err:
        assert err.code == 400


def test_token_auth(api):
    base = api(token="s3cret")
    assert req(base + "/health")[0] == 200
    assert req(base + "/skills")[0] == 401
    assert req(base + "/skills", token="wrong")[0] == 401
    assert req(base + "/skills", token="s3cret")[0] == 200
    assert req(base + "/chat", {"message": "list"})[0] == 401


def test_cors_opt_in(api):
    plain = api()
    assert "Access-Control-Allow-Origin" not in req(plain + "/skills")[2]
    cors = api(cors=True)
    assert req(cors + "/skills")[2]["Access-Control-Allow-Origin"] == "*"
    assert req(cors + "/skills", method="OPTIONS")[0] == 204


def test_mcp_streamable_http(api):
    base = api()
    s, body, _ = req(base + "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert s == 200 and body["result"]["serverInfo"]["name"] == "skillab-hub"
    s, body, _ = req(base + "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert s == 202
    batch = [{"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
             {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_skills", "arguments": {"query": "git"}}}]
    s, body, _ = req(base + "/mcp", batch)
    assert isinstance(body, list) and body[1]["result"]["structuredContent"]["suggestions"]
    assert req(base + "/mcp")[0] == 405


def test_openapi_spec_shape():
    spec = openapi_spec()
    for path, ops in spec["paths"].items():
        for op in ops.values():
            assert op["operationId"] and op["responses"], path
    committed = json.loads((ROOT / "integrations" / "openapi.json").read_text(encoding="utf-8"))
    assert committed == spec, "regenerate with: skillab-hub openapi --out integrations/openapi.json"
