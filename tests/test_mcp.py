from __future__ import annotations

import io
import json

import pytest

from skillab_hub.mcp_server import TOOLS, Server, serve


@pytest.fixture
def server(loaded):
    return Server(loaded)


def call(server, name, args, rid=1):
    res = server.handle({"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return res["result"]


def test_initialize_and_list(server):
    init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
    assert init["result"]["protocolVersion"] == "2024-11-05"
    assert init["result"]["serverInfo"]["name"] == "skillab-hub"
    tools = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"search_skills", "get_skill", "convert_skill"} <= names
    assert server.handle({"jsonrpc": "2.0", "id": 3, "method": "ping"})["result"] == {}


@pytest.mark.parametrize("name,args", [
    ("search_skills", {"query": "pdf"}),
    ("list_skills", {}),
    ("get_skill", {"name": "pdf-tools@1.0.0", "include_files": True}),
    ("convert_skill", {"source": "pdf-tools", "to": "cursor"}),
    ("lint_skill", {"source": "misc-helper"}),
    ("diff_skill", {"from": "pdf-tools@1.0.0", "to": "pdf-tools@1.1.0"}),
    ("chat", {"message": "find me a skill for csv"}),
])
def test_every_tool_has_suggestions(server, name, args):
    result = call(server, name, args)
    assert result["isError"] is False
    assert result["structuredContent"]["suggestions"]
    assert "suggestions" in json.loads(result["content"][0]["text"])


def test_install_tool(server, tmp_path):
    result = call(server, "install_skill", {"spec": "csv-analyzer", "target": str(tmp_path), "to": "continue"})
    assert (tmp_path / ".continue" / "rules" / "csv-analyzer.md").is_file()
    assert result["structuredContent"]["suggestions"]


def test_inline_convert_and_lint(server):
    md = "---\nname: inline-one\ndescription: Stuff.\n---\nDo the thing carefully."
    res = call(server, "convert_skill", {"skill_md": md, "to": "gemini"})["structuredContent"]
    assert res["main"] == "GEMINI.md"
    lint = call(server, "lint_skill", {"skill_md": md})["structuredContent"]
    assert {i["code"] for i in lint["issues"]} >= {"W101", "W102", "W103"}


def test_chat_keeps_context(server):
    call(server, "chat", {"message": "find csv"})
    res = call(server, "chat", {"message": "convert this to windsurf"})["structuredContent"]
    assert res["intent"]["action"] == "convert" and res["result"]["main"] == ".windsurf/rules/csv-analyzer.md"


def test_tool_errors(server):
    res = call(server, "get_skill", {"name": "nope"})
    assert res["isError"] is True and res["structuredContent"]["suggestions"]
    res = call(server, "search_skills", {})
    assert res["isError"] is True
    bad = server.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "x"}})
    assert bad["error"]["code"] == -32602


def test_protocol_errors(server):
    assert server.handle({"jsonrpc": "2.0", "id": 1, "method": "nope"})["error"]["code"] == -32601
    assert server.handle(["not", "a", "dict"])["error"]["code"] == -32600
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_serve_stdio(loaded):
    lines = "\n".join([json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}), "", "{bad json"]) + "\n"
    out = io.StringIO()
    serve(loaded, io.StringIO(lines), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert replies[0]["result"]["tools"] == TOOLS
    assert replies[1]["error"]["code"] == -32700


def test_schemas_valid_shape():
    for tool in TOOLS:
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert set(schema["required"]) <= set(schema["properties"])
