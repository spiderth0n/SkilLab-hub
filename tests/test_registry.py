from __future__ import annotations

import json

import pytest
from conftest import EXAMPLES, make_skill

from skillab_hub.model import SkillError, read_skill_dir
from skillab_hub.registry import LOCK_NAME, Registry


@pytest.fixture
def reg(tmp_path):
    r = Registry(tmp_path / "home")
    r.add(make_skill(version="1.0.0"), message="first")
    r.add(make_skill(version="1.1.0", description="Convert demo files into PDF reports. Use when asked for a report."),
          message="pdf output")
    r.add(make_skill(version="1.1.5", body="patched body"))
    return r


def test_env_home(monkeypatch, tmp_path):
    monkeypatch.setenv("SKILLAB_HUB_HOME", str(tmp_path / "x"))
    assert Registry().home == tmp_path / "x"


def test_versions_sorted_and_latest(reg):
    assert reg.versions("demo-skill") == ["1.0.0", "1.1.0", "1.1.5"]
    assert reg.latest("demo-skill") == "1.1.5"
    assert (reg.home / "index.json").is_file()


@pytest.mark.parametrize("spec,expected", [
    ("demo-skill", "1.1.5"), ("demo-skill@latest", "1.1.5"), ("demo-skill@1.0.0", "1.0.0"),
    ("demo-skill@1.1", "1.1.5"), ("demo-skill@1", "1.1.5"), ("demo-skill@v1.0.0", "1.0.0"),
])
def test_resolve(reg, spec, expected):
    assert reg.resolve(spec) == ("demo-skill", expected)


def test_resolve_errors(reg):
    with pytest.raises(SkillError, match="did you mean demo-skill"):
        reg.resolve("demo-skil")
    with pytest.raises(SkillError, match="no version 2"):
        reg.resolve("demo-skill@2")


def test_add_duplicate_and_force(reg):
    with pytest.raises(SkillError, match="identical"):
        reg.add(make_skill(version="1.0.0"))
    with pytest.raises(SkillError, match="different content"):
        reg.add(make_skill(version="1.0.0", body="x"))
    reg.add(make_skill(version="1.0.0", body="forced"), force=True)
    assert reg.get("demo-skill@1.0.0").body == "forced"


def test_add_invalid_name(reg):
    with pytest.raises(SkillError):
        reg.add(make_skill(name="Bad Name"))
    with pytest.raises(SkillError):
        reg.add(make_skill(name=""))
    with pytest.raises(SkillError):
        reg.add(make_skill(), version="one")


def test_add_bump(reg):
    info = reg.add(make_skill(body="new"), bump="minor", message="new stuff")
    assert info == {**info, "version": "1.2.0", "previous": "1.1.5"}
    stored = reg.get("demo-skill@1.2.0")
    assert stored.version == "1.2.0" and stored.body == "new"
    assert reg.bump("demo-skill", "major")["version"] == "2.0.0"


def test_older_version_previous(reg):
    info = reg.add(make_skill(version="1.0.5"))
    assert info["previous"] == "1.0.0"


def test_get_roundtrip_keeps_files(reg):
    s = reg.get("demo-skill")
    assert s.files["assets/logo.bin"] == bytes(range(256))


def test_changelog(reg):
    log = reg.changelog("demo-skill")
    assert [c["version"] for c in log] == ["1.1.5", "1.1.0", "1.0.0"]
    assert log[1]["message"] == "pdf output"
    assert log[2]["message"] == "first"


def test_remove(reg):
    assert reg.remove("demo-skill@1.0.0")["removed"] == ["1.0.0"]
    assert reg.versions("demo-skill") == ["1.1.0", "1.1.5"]
    assert reg.remove("demo-skill")["removed"] == ["1.1.0", "1.1.5"]
    assert reg.names() == []
    with pytest.raises(SkillError):
        reg.remove("demo-skill")


def test_diff(reg):
    d = reg.diff("demo-skill@1.0.0", "demo-skill@1.1.0")
    assert d["fields"]["description"]["to"].startswith("Convert demo files into PDF")
    assert "version" in d["fields"]
    assert "-description: Convert demo files into reports." in d["patch"]
    assert d["stats"]["added_lines"] >= 1 and not d["identical"]


def test_diff_defaults_and_short_version(reg):
    assert reg.diff("demo-skill")["from"] == "demo-skill@1.1.0"
    assert reg.diff("demo-skill@1.1.0")["from"] == "demo-skill@1.0.0"
    assert reg.diff("demo-skill@1.0.0", "1.1.5")["to"] == "demo-skill@1.1.5"
    with pytest.raises(SkillError, match="first version"):
        reg.diff("demo-skill@1.0.0")


def test_diff_files_and_binary(tmp_path):
    r = Registry(tmp_path)
    r.add(make_skill(version="1.0.0"))
    files = dict(make_skill().files)
    files["assets/logo.bin"] = bytes(range(255, -1, -1))
    files["scripts/new.py"] = b"print(1)\n"
    del files["references/guide.md"]
    r.add(make_skill(version="1.0.1", files=files, executable={"scripts/run.sh"}))
    d = r.diff("demo-skill@1.0.0", "demo-skill@1.0.1")
    assert d["files"] == {"added": ["scripts/new.py"], "removed": ["references/guide.md"], "changed": ["assets/logo.bin"]}
    assert "Binary file assets/logo.bin differs" in d["patch"]


def test_diff_single_version(tmp_path):
    r = Registry(tmp_path)
    r.add(make_skill())
    with pytest.raises(SkillError, match="only one version"):
        r.diff("demo-skill")


def test_search_ranking_and_stemming(tmp_path):
    r = Registry(tmp_path)
    r.add(read_skill_dir(EXAMPLES / "pdf-tools"))
    r.add(read_skill_dir(EXAMPLES / "csv-analyzer"))
    r.add(read_skill_dir(EXAMPLES / "commit-message-writer"))
    hits = r.search("PDFs")
    assert hits[0]["name"] == "pdf-tools" and hits[0]["snippet"]
    assert r.search("git commit")[0]["name"] == "commit-message-writer"
    assert r.search("spreadsheet")[0]["name"] == "csv-analyzer"
    assert r.search("pdf", tag="csv") == []
    assert r.search("zzzz") == []
    partial = r.search("csv banana")
    assert partial and partial[0]["partial"] is True
    assert len(r.search("", limit=2)) == 2


def test_similar(loaded):
    pdf = loaded.registry.get("pdf-tools")
    assert "pdf-tools" not in loaded.registry.similar(pdf)


def test_summaries_tag(reg):
    assert reg.summaries(tag="DEMO")[0]["name"] == "demo-skill"
    assert reg.summaries(tag="nope") == []


def test_install_lock_and_pin(reg, tmp_path):
    target = tmp_path / "proj"
    res = reg.install("demo-skill@1.0.0", target)
    assert "demo-skill/SKILL.md" in res["written"]
    lock = json.loads((target / LOCK_NAME).read_text())
    assert lock["skills"]["demo-skill"]["version"] == "1.0.0"
    reg.pin("demo-skill@1.1.0", target, "cursor")
    res = reg.install("demo-skill", target, "cursor")
    assert res["version"] == "1.1.0" and res["pinned"] is True
    assert ".cursor/rules/demo-skill.mdc" in res["written"]
    again = reg.install_locked(target)
    assert again[0]["version"] == "1.1.0"


def test_install_locked_missing(reg, tmp_path):
    with pytest.raises(SkillError):
        reg.install_locked(tmp_path / "none")


def test_unknown_skill(reg):
    with pytest.raises(SkillError):
        reg.versions("nope")
    with pytest.raises(SkillError):
        reg.changelog("nope")
