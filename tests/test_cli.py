from __future__ import annotations

import json

import pytest
from conftest import EXAMPLES
from typer.testing import CliRunner

from skillab_hub.cli import app


@pytest.fixture
def run(tmp_path):
    runner = CliRunner()
    home = str(tmp_path / "home")

    def invoke(*args, input=None):
        return runner.invoke(app, ["--home", home, *[str(a) for a in args]], input=input)
    return invoke


@pytest.fixture
def seeded(run):
    assert run("add", EXAMPLES).exit_code == 0
    return run


def test_version(run):
    r = run("--version")
    assert r.exit_code == 0 and "skillab-hub 0.1.0" in r.output


def test_add_list_search_show(seeded):
    r = seeded("list")
    assert "pdf-tools" in r.output and "Next:" in r.output
    r = seeded("search", "pdf")
    assert r.output.splitlines()[0].startswith("pdf-tools 1.1.0")
    r = seeded("show", "pdf-tools@1.0.0", "--no-body")
    assert "pdf-tools@1.0.0" in r.output and "Next:" in r.output


def test_json_output_has_suggestions(seeded):
    for args in (["list"], ["search", "csv"], ["show", "csv-analyzer"], ["formats"], ["versions", "pdf-tools"],
                 ["diff", "pdf-tools"], ["convert", "pdf-tools", "--to", "gemini"], ["lint", "pdf-tools"]):
        r = seeded("--json", *args)
        assert r.exit_code == 0, (args, r.output)
        assert "suggestions" in json.loads(r.output), args


def test_numbered_suggestions(seeded):
    r = seeded("search", "pdf")
    assert "  1) show pdf-tools" in r.output and "$ skillab-hub show pdf-tools" in r.output


def test_convert_print_and_write(seeded, tmp_path):
    r = seeded("convert", "pdf-tools", "--to", "cursor")
    assert "alwaysApply: false" in r.output and "round-trip: lossless" in r.output and "warning:" in r.output
    out = tmp_path / "proj"
    r = seeded("convert", EXAMPLES / "csv-analyzer", "--to", "gemini", "--out", out)
    assert r.exit_code == 0 and (out / "GEMINI.md").is_file()
    r = seeded("convert", out / "GEMINI.md", "--to", "claude", "--out", tmp_path / "back")
    assert (tmp_path / "back" / "csv-analyzer" / "SKILL.md").is_file()


def test_convert_errors(seeded):
    r = seeded("convert", "pdf-tools", "--to", "word")
    assert r.exit_code == 1 and "unknown format" in r.output
    r = seeded("show", "nope")
    assert r.exit_code == 1 and "unknown skill" in r.output


def test_lint_exit_codes(seeded):
    assert seeded("lint", "pdf-tools").exit_code == 0
    r = seeded("lint", EXAMPLES / "misc-helper")
    assert r.exit_code == 1 and "suggested description" in r.output
    assert seeded("lint", "--strict", EXAMPLES / "commit-message-writer").exit_code == 0


def test_diff_versions_bump_remove(seeded):
    r = seeded("diff", "pdf-tools@1.0.0", "pdf-tools@1.1.0")
    assert "+description: Extract text from PDFs, merge" in r.output
    assert "1.1.0" in seeded("changelog", "pdf-tools").output
    assert "1.0.0 -> 1.1.0" in seeded("bump", "commit-message-writer", "--part", "minor").output
    assert "removed misc-helper" in seeded("remove", "misc-helper").output


def test_install_pin_lock(seeded, tmp_path):
    target = tmp_path / "proj"
    r = seeded("install", "pdf-tools@1.0.0", "--target", target, "--to", "windsurf")
    assert r.exit_code == 0 and (target / ".windsurf" / "rules" / "pdf-tools.md").is_file()
    r = seeded("pin", "csv-analyzer", "--target", target)
    assert "pinned csv-analyzer@0.2.0" in r.output
    r = seeded("install", "--from-lock", "--target", target)
    assert "installed csv-analyzer@0.2.0" in r.output and "installed pdf-tools@1.0.0 (windsurf)" in r.output


def test_add_bump_and_message(seeded):
    r = seeded("add", EXAMPLES / "pdf-tools", "--bump", "patch", "-m", "typo fix")
    assert "added pdf-tools@1.1.1 (previous 1.1.0)" in r.output
    assert "typo fix" in seeded("versions", "pdf-tools").output


def test_wizard_numbered_and_free_text(run, tmp_path):
    answers = "\n".join(["Invoice Parser", "parse invoices into JSON", "2", "invoices, billing", "1"]) + "\n"
    r = run("new", "--out", tmp_path, input=answers)
    assert r.exit_code == 0, r.output
    assert "  1) Parse invoices into JSON. Use when the user asks to parse invoices into JSON." in r.output
    text = (tmp_path / "invoice-parser" / "SKILL.md").read_text(encoding="utf-8")
    assert "Use whenever the user mentions invoice parser" in text
    assert "tags: invoices, billing" in text
    assert (tmp_path / "invoice-parser" / "scripts" / "run.py").is_file()
    assert "add it to the library" in r.output


def test_wizard_free_text_description_and_retry(run, tmp_path):
    answers = "\n".join(["notes", "", "Take meeting notes. Use when the user pastes a transcript.", "2", "9", "4"]) + "\n"
    r = run("new", "--out", tmp_path, input=answers)
    assert r.exit_code == 0, r.output
    assert "Please pick 1-4" in r.output
    text = (tmp_path / "notes" / "SKILL.md").read_text(encoding="utf-8")
    assert "Take meeting notes. Use when the user pastes a transcript." in text
    assert not (tmp_path / "notes" / "scripts").exists()


def test_wizard_yes(run, tmp_path):
    r = run("new", "--yes", "--name", "quick-one", "--out", tmp_path)
    assert r.exit_code == 0 and (tmp_path / "quick-one" / "SKILL.md").is_file()


def test_chat_one_shot_and_session(seeded):
    r = seeded("chat", "--no-llm", "find", "me", "a", "skill", "for", "PDFs")
    assert "pdf-tools" in r.output and "1) show pdf-tools" in r.output
    r = seeded("chat", "--no-llm", input="search csv\n1\nconvert this to codex\nquit\n")
    assert r.exit_code == 0
    assert "csv-analyzer" in r.output and "AGENTS.md" in r.output and "Bye." in r.output


def test_chat_json(seeded):
    r = seeded("--json", "chat", "--no-llm", "list")
    data = json.loads(r.output)
    assert data["intent"]["action"] == "list" and data["suggestions"]


def test_build_site_and_openapi(run, tmp_path):
    r = run("build-site", "--examples", EXAMPLES, "--out", tmp_path / "site")
    assert r.exit_code == 0 and (tmp_path / "site" / "index.html").is_file()
    r = run("openapi", "--out", tmp_path / "o.json")
    assert json.loads((tmp_path / "o.json").read_text())["openapi"] == "3.1.0"
    assert '"openapi"' in run("openapi").output


def test_mcp_stdio_via_cli(seeded):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "search_skills", "arguments": {"query": "csv"}}}]
    r = seeded("mcp", input="\n".join(json.dumps(m) for m in msgs) + "\n")
    lines = [json.loads(x) for x in r.output.splitlines() if x.strip()]
    assert lines[1]["result"]["structuredContent"]["results"][0]["name"] == "csv-analyzer"
