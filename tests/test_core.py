from __future__ import annotations

import pytest
from conftest import EXAMPLES, make_skill

from skillab_hub.core import inline_source, scaffold
from skillab_hub.model import SkillError, write_skill_dir


def assert_suggestions(res, at_least=1):
    sugg = res["suggestions"]
    assert isinstance(sugg, list) and len(sugg) >= at_least
    for s in sugg:
        assert set(s) == {"text", "command", "intent"}
        assert isinstance(s["text"], str) and s["text"]
        if s["intent"]:
            assert s["intent"]["action"] in {"search", "show", "list", "convert", "diff", "lint", "versions",
                                             "install", "bump", "formats"}


def test_add_folder_of_examples(loaded):
    names = loaded.registry.names()
    assert names == ["commit-message-writer", "csv-analyzer", "misc-helper", "pdf-tools"]
    assert loaded.registry.versions("pdf-tools") == ["1.0.0", "1.1.0"]


def test_every_method_returns_suggestions(loaded, tmp_path):
    hub = loaded
    for res in [hub.list(), hub.search("pdf"), hub.search("nothing-matches-this"), hub.show("pdf-tools"),
                hub.get("pdf-tools"), hub.versions("pdf-tools"), hub.diff("pdf-tools"), hub.formats(),
                hub.convert("pdf-tools", "gemini"), hub.lint("misc-helper"), hub.lint("pdf-tools"),
                hub.install("csv-analyzer", tmp_path / "t"), hub.pin("pdf-tools@1.0.0", tmp_path / "t"),
                hub.install_locked(tmp_path / "t"), hub.bump("commit-message-writer", "minor")]:
        assert_suggestions(res)


def test_add_suggests_similar_and_bump(hub, tmp_path):
    write_skill_dir(make_skill(name="pdf-reader", tags=["pdf"]), tmp_path / "a")
    write_skill_dir(make_skill(name="pdf-writer", tags=["pdf"]), tmp_path / "b")
    hub.add(tmp_path / "a")
    res = hub.add(tmp_path / "b")
    texts = " | ".join(s["text"] for s in res["suggestions"])
    assert "similar skill" in texts and "pdf-reader" in texts
    assert "bump to 1.3.0" in texts


def test_add_lint_rewrite_suggestion(hub):
    res = hub.add(EXAMPLES / "misc-helper")
    first = res["suggestions"][0]["text"]
    assert first.startswith("lint:") and "suggested rewrite" in first


def test_add_previous_suggests_diff(loaded):
    res = loaded.add(EXAMPLES / "pdf-tools", bump="patch")
    diff = [s for s in res["suggestions"] if s["intent"] and s["intent"]["action"] == "diff"]
    assert diff[0]["intent"]["args"]["versions"] == ["1.1.0", "1.1.1"]


def test_search_suggestions(loaded):
    res = loaded.search("pdf")
    assert res["suggestions"][0]["intent"] == {"action": "show", "args": {"skill": "pdf-tools"}}
    empty = loaded.search("quantum banana")
    assert empty["suggestions"][0]["intent"]["action"] == "list"


def test_convert_from_path_and_registry(loaded, tmp_path):
    res = loaded.convert(EXAMPLES / "pdf-tools", "cursor", out=tmp_path / "proj")
    assert res["from"] == "claude" and res["roundtrip_ok"]
    assert (tmp_path / "proj" / ".cursor" / "rules" / "pdf-tools.mdc").is_file()
    assert res["written"]
    reg = loaded.convert("pdf-tools@1.0.0", "openai")
    assert reg["from"] == "registry" and reg["skill"] == "pdf-tools@1.0.0"
    texts = [s["text"] for s in reg["suggestions"]]
    assert any("also export" in t for t in texts)
    assert any("SkilLab-test" in t for t in texts)


def test_convert_reports_lossy(loaded, monkeypatch):
    from skillab_hub import formats

    monkeypatch.setattr(formats, "roundtrip_lossy", lambda s, f: ["tags"])
    res = loaded.convert("pdf-tools", "cline")
    assert not res["roundtrip_ok"] and res["lossy_fields"] == ["tags"]
    assert any("Round-trip check" in w for w in res["warnings"])
    assert res["suggestions"][0]["intent"]["args"]["to"] == "claude"


def test_lint_paths(hub, tmp_path):
    res = hub.lint(EXAMPLES / "misc-helper")
    assert not res["ok"] and res["suggested_description"]
    missing = hub.lint(tmp_path / "nothing")
    assert missing["issues"][0]["code"] == "E001"
    assert hub.lint(make_skill())["ok"]


def test_show_and_get(loaded):
    res = loaded.show("pdf-tools@1.0.0")
    assert res["skill"]["ref"] == "pdf-tools@1.0.0" and res["versions"] == ["1.0.0", "1.1.0"]
    got = loaded.get("pdf-tools", include_files=True)
    assert got["skill_md"].startswith("---\nname: pdf-tools")
    assert "scripts/merge.py" in got["skill"]["files"]


def test_remove(loaded):
    res = loaded.remove("misc-helper")
    assert res["removed"] == ["0.1.0"]
    with pytest.raises(SkillError):
        loaded.show("misc-helper")


def test_new_skill(hub, tmp_path):
    res = hub.new_skill("Invoice Parser", "Parse invoices into JSON. Use when the user shares an invoice.",
                        ["invoices"], ["scripts", "references"], tmp_path)
    assert res["path"].endswith("invoice-parser")
    assert res["lint"] == []
    assert res["suggestions"][0]["text"] == "add it to the library"


def test_scaffold_files():
    s = scaffold("x y", "Do x. Use when asked.", [], ["scripts"])
    assert "scripts/run.py" in s.files and s.executable == {"scripts/run.py"}


def test_inline_source():
    skill, tmp = inline_source("---\nname: inl\ndescription: d\n---\nbody", {"a.txt": "hi"})
    with tmp:
        assert skill.name == "inl" and skill.files == {"a.txt": b"hi"}
