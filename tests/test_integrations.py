from __future__ import annotations

import json

import pytest
from conftest import ROOT

from skillab_hub.formats import FORMATS
from skillab_hub.mcp_server import TOOLS

INTEGRATIONS = ROOT / "integrations"


@pytest.mark.parametrize("name", [
    "README.md", "claude-code.md", "claude-desktop.json", "cursor.md", "codex.md", "gemini-cli.md", "windsurf.md",
    "cline.md", "continue.md", "openai-gpts.md", "grok-bot.md", "generic-http.md", "AGENTS-snippet.md", "openapi.json",
])
def test_integration_files_exist(name):
    path = INTEGRATIONS / name
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    if name.endswith(".json"):
        json.loads(text)
    else:
        assert "skillab-hub" in text


def test_claude_desktop_config():
    cfg = json.loads((INTEGRATIONS / "claude-desktop.json").read_text(encoding="utf-8"))
    assert cfg["mcpServers"]["skillab-hub"]["args"] == ["mcp"]


def test_replin_manifest_matches_tools():
    manifest = json.loads((ROOT / "replin" / "sample-manifest.json").read_text(encoding="utf-8"))
    assert [t["name"] for t in manifest["tools"]] == [t["name"] for t in TOOLS]
    assert manifest["command"] == "skillab-hub-mcp"


def test_readme_matrix_lists_every_format():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for key in FORMATS:
        assert "`%s`" % key in readme, key
    assert "SkilLab-test" in readme


def test_license_and_eula():
    assert "MIT License" in (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "SkilLab-hub" in (ROOT / "EULA.md").read_text(encoding="utf-8")
