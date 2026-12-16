from __future__ import annotations

import json
import subprocess
import sys

import pytest
from conftest import POSIX, make_skill

from skillab_hub import formats
from skillab_hub.formats import FORMATS, detect_format, export, get_format, import_path, merge_sections
from skillab_hub.model import Skill, SkillError, diff_fields

ALL = sorted(FORMATS)


@pytest.mark.parametrize("fmt", ALL)
def test_roundtrip_lossless(fmt, skill):
    assert formats.roundtrip_lossy(skill, fmt) == []


@pytest.mark.parametrize("fmt", ALL)
def test_roundtrip_minimal(fmt):
    s = Skill(name="tiny", description="Tiny. Use when testing.", body="")
    assert formats.roundtrip_lossy(s, fmt) == []


@pytest.mark.parametrize("fmt", ALL)
def test_roundtrip_unicode_and_tricky(fmt):
    s = make_skill(description="Résumé helper --> with \"quotes\": yes. Use when the user says 'cv'.",
                   body="# Ünïcode\n\n<!-- a comment -->\n\n###### Deep heading\n\n> quote\n\nend -->")
    assert formats.roundtrip_lossy(s, fmt) == []


@pytest.mark.parametrize("fmt", ALL)
def test_export_has_main_file(fmt, skill):
    conv = export(skill, fmt)
    assert conv.main in conv.files
    assert conv.text()


def test_lossy_warnings_reported(skill):
    assert export(skill, "claude").warnings == []
    assert export(skill, "grokbot").warnings == []
    cursor = " ".join(export(skill, "cursor").warnings)
    assert "version" in cursor and "cannot bundle files" in cursor
    assert any("always on" in w for w in export(skill, "cline").warnings)
    assert any("every session" in w for w in export(skill, "gemini").warnings)
    assert any("user-invoked" in w for w in export(skill, "mcp").warnings)
    assert any("embedded" in w for w in export(skill, "openai").warnings)


def test_windsurf_limit_warning():
    s = make_skill(body="x" * 7000, files={}, executable=set())
    assert any("6000" in w for w in export(s, "windsurf").warnings)


def test_openai_limits():
    s = make_skill(description="d " * 400, body="y" * 9000)
    conv = export(s, "openai")
    data = json.loads(conv.text())
    assert len(data["assistant"]["description"]) <= 512
    assert any("8,000" in w for w in conv.warnings)
    assert any("512" in w for w in conv.warnings)


def test_cursor_frontmatter(skill):
    text = export(skill, "cursor").text()
    assert text.startswith("---\ndescription: ")
    assert "alwaysApply: false" in text
    assert export(skill, "cursor").main == ".cursor/rules/demo-skill.mdc"


def test_windsurf_and_continue_frontmatter(skill):
    assert "trigger: model_decision" in export(skill, "windsurf").text()
    assert "name: demo-skill" in export(skill, "continue").text()


def test_section_headings_demoted(skill):
    text = export(skill, "agents_md").text()
    assert "## Skill: demo-skill" in text
    assert "\n## Demo\n" in text and "\n### Steps\n" in text
    assert "# not a heading" in text and "## not a heading" not in text


def test_merge_sections_insert_replace():
    a = export(make_skill(name="one"), "agents_md").text()
    b = export(make_skill(name="two"), "agents_md").text()
    merged = merge_sections("# My project\n\nRules here.\n", a)
    merged = merge_sections(merged, b)
    assert merged.startswith("# My project")
    assert merged.count("skillab:begin") == 2
    a2 = export(make_skill(name="one", body="changed body"), "agents_md").text()
    merged = merge_sections(merged, a2)
    assert merged.count("skillab:begin one") == 1
    assert "changed body" in merged


def test_write_merges_agents_md(tmp_path):
    (tmp_path / "AGENTS.md").write_text("# Project\n\nKeep me.\n", encoding="utf-8")
    export(make_skill(name="one"), "codex").write(tmp_path)
    export(make_skill(name="two"), "codex").write(tmp_path)
    text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert "Keep me." in text and "skillab:begin one" in text and "skillab:begin two" in text
    with pytest.raises(SkillError):
        import_path(tmp_path / "AGENTS.md", "codex")
    s, _ = import_path(tmp_path / "AGENTS.md", "codex", "two")
    assert s.name == "two"
    with pytest.raises(SkillError):
        import_path(tmp_path / "AGENTS.md", "codex", "three")


def test_write_sets_exec_bits(tmp_path, skill):
    written = export(skill, "cursor").write(tmp_path)
    script = tmp_path / ".skillab" / "resources" / "demo-skill" / "scripts" / "run.sh"
    assert script in written
    if POSIX:
        assert script.stat().st_mode & 0o100


def test_import_handwritten_cursor_rule(tmp_path):
    rule = tmp_path / ".cursor" / "rules" / "style-guide.mdc"
    rule.parent.mkdir(parents=True)
    rule.write_text("---\ndescription: House style. Use when writing docs.\nglobs: '*.md'\nalwaysApply: false\n---\n\nUse short sentences.\n",
                    encoding="utf-8")
    s, fmt = import_path(rule)
    assert fmt == "cursor"
    assert s.name == "style-guide" and s.body == "Use short sentences."
    assert s.description == "House style. Use when writing docs."


def test_import_handwritten_cline_rule(tmp_path):
    rule = tmp_path / ".clinerules" / "testing.md"
    rule.parent.mkdir(parents=True)
    rule.write_text("# Testing\n\nAlways run the tests.\n\n- use pytest\n", encoding="utf-8")
    s, fmt = import_path(rule)
    assert fmt == "cline"
    assert s.name == "testing"
    assert s.description == "Always run the tests."
    assert s.body == "- use pytest"


def test_import_plain_openai_json(tmp_path):
    path = tmp_path / "gpt.json"
    path.write_text(json.dumps({"name": "My GPT", "description": "d", "instructions": "do it"}), encoding="utf-8")
    s, fmt = import_path(path)
    assert fmt == "openai" and s.name == "my-gpt" and s.body == "do it"


def test_import_project_root_dirs(tmp_path, skill):
    export(skill, "windsurf").write(tmp_path)
    s, fmt = import_path(tmp_path)
    assert fmt == "windsurf" and s.name == "demo-skill"


def test_import_folder_of_skills_needs_name(tmp_path):
    export(make_skill(name="aa"), "claude").write(tmp_path)
    export(make_skill(name="bb"), "claude").write(tmp_path)
    with pytest.raises(SkillError):
        import_path(tmp_path, "claude")
    assert import_path(tmp_path, "claude", "bb")[0].name == "bb"


@pytest.mark.parametrize("rel,fmt", [
    ("x/SKILL.md", "claude"), ("r.mdc", "cursor"), (".windsurf/rules/a.md", "windsurf"),
    (".clinerules/a.md", "cline"), (".continue/rules/a.md", "continue"), ("GEMINI.md", "gemini"),
    ("AGENTS.md", "agents_md"), ("m/prompts.json", "mcp"), ("a.openai.json", "openai"),
])
def test_detect_format(tmp_path, rel, fmt):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    assert detect_format(path) == fmt


def test_detect_unknown(tmp_path):
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    with pytest.raises(SkillError):
        detect_format(tmp_path / "notes.txt")
    with pytest.raises(SkillError):
        detect_format(tmp_path / "empty")
    with pytest.raises(SkillError):
        import_path(tmp_path / "missing")


def test_aliases():
    assert get_format("Anthropic").key == "claude"
    assert get_format("GEMINI.md").key == "gemini"
    assert get_format("gpt").key == "openai"
    with pytest.raises(SkillError):
        get_format("word")


def test_export_needs_name():
    with pytest.raises(SkillError):
        export(Skill(name=""), "claude")


def test_generated_mcp_server_runs(tmp_path, skill):
    conv = export(skill, "mcp")
    conv.write(tmp_path)
    server = tmp_path / "demo-skill-mcp" / "server.py"
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "prompts/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "prompts/get", "params": {"name": "demo-skill", "arguments": {"task": "do X"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "skill://demo-skill/scripts/run.sh"}},
        {"jsonrpc": "2.0", "id": 6, "method": "resources/read", "params": {"uri": "skill://demo-skill/assets/logo.bin"}},
        {"jsonrpc": "2.0", "id": 7, "method": "prompts/get", "params": {"name": "nope"}},
        {"jsonrpc": "2.0", "id": 8, "method": "bogus"},
    ]
    proc = subprocess.run([sys.executable, str(server)], input="\n".join(json.dumps(m) for m in msgs) + "\nnot json\n",
                          capture_output=True, text=True, timeout=30)
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    by_id = {r["id"]: r for r in replies}
    assert by_id[1]["result"]["serverInfo"]["name"] == "demo-skill-skill"
    assert by_id[2]["result"]["prompts"][0]["name"] == "demo-skill"
    text = by_id[3]["result"]["messages"][0]["content"]["text"]
    assert text.startswith("# Demo") and text.endswith("do X")
    assert len(by_id[4]["result"]["resources"]) == 3
    assert by_id[5]["result"]["contents"][0]["text"].startswith("#!/bin/sh")
    assert "blob" in by_id[6]["result"]["contents"][0]
    assert by_id[7]["error"]["code"] == -32602
    assert by_id[8]["error"]["code"] == -32601
    assert by_id[None]["error"]["code"] == -32700


def test_roundtrip_detects_loss(monkeypatch, skill):
    real = formats.FORMATS["cursor"]

    def lossy_import(path, name):
        return real.importer(path, name).replace(tags=[])

    monkeypatch.setitem(formats.FORMATS, "cursor", formats.Format(
        "cursor", real.label, real.target, True, real.exporter, lossy_import))
    assert formats.roundtrip_lossy(skill, "cursor") == ["tags"]
    assert diff_fields(skill, skill) == []
