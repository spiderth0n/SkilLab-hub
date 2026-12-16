from __future__ import annotations

import pytest
from conftest import POSIX, make_skill

from skillab_hub.model import (
    Skill,
    SkillError,
    bump_version,
    diff_fields,
    dump_frontmatter,
    is_semver,
    parse_frontmatter,
    parse_version,
    read_skill_dir,
    safe_rel,
    slugify,
    split_tags,
    write_skill_dir,
)


def test_parse_frontmatter_basic():
    fm, body = parse_frontmatter("---\nname: x\ndescription: y\n---\n\n# Body\n")
    assert fm == {"name": "x", "description": "y"}
    assert body.strip() == "# Body"


def test_parse_frontmatter_crlf_and_bom():
    fm, body = parse_frontmatter("\ufeff---\r\nname: x\r\n---\r\nhello\r\n")
    assert fm["name"] == "x"
    assert body == "hello\n"


def test_parse_frontmatter_none():
    assert parse_frontmatter("# just markdown") == ({}, "# just markdown")


def test_parse_frontmatter_invalid():
    with pytest.raises(SkillError):
        parse_frontmatter("---\n- a\n- b\n---\n")
    with pytest.raises(SkillError):
        parse_frontmatter("---\nname: [unclosed\n---\n")


def test_dates_become_strings():
    fm, _ = parse_frontmatter("---\nname: x\ncreated: 2026-01-02\n---\n")
    assert fm["created"] == "2026-01-02"


def test_dump_roundtrip():
    text = dump_frontmatter({"name": "a", "description": "b: c"}, "\n\nbody\n")
    fm, body = parse_frontmatter(text)
    assert fm == {"name": "a", "description": "b: c"}
    assert body.strip() == "body"


def test_skill_md_roundtrip(skill):
    again = Skill.from_skill_md(skill.to_skill_md(), skill.files, skill.executable)
    assert diff_fields(skill, again, check_exec=True) == []


def test_version_and_tags_in_metadata(skill):
    fm, _ = parse_frontmatter(skill.to_skill_md())
    assert fm["metadata"]["version"] == "1.2.3"
    assert fm["metadata"]["tags"] == "demo, reports"
    assert fm["metadata"]["author"] == "me"
    assert fm["license"] == "MIT"


def test_top_level_version_and_tags_list_accepted():
    s = Skill.from_skill_md("---\nname: a\ndescription: d\nversion: 2.0.0\ntags: [x, y, x]\n---\nb")
    assert s.version == "2.0.0"
    assert s.tags == ["x", "y"]
    assert s.extra == {}


def test_description_whitespace_collapsed():
    assert Skill(name="a", description="  one\n  two  ").description == "one two"


def test_split_tags():
    assert split_tags("a, b,,a") == ["a", "b"]
    assert split_tags(None) == []
    assert split_tags([1, "x"]) == ["1", "x"]


def test_to_from_dict_binary(skill):
    data = skill.to_dict()
    assert "base64" in data["files"]["assets/logo.bin"]
    assert data["files"]["references/guide.md"] == {"text": "# Guide\n"}
    assert Skill.from_dict(data) == skill


def test_to_dict_without_files(skill):
    data = skill.to_dict(include_files=False)
    assert data["files"] == sorted(skill.files)


def test_fingerprint_changes(skill):
    assert skill.fingerprint() != skill.replace(body="other").fingerprint()
    assert skill.fingerprint() == make_skill().fingerprint()


def test_versions():
    assert parse_version("1.2.3") < parse_version("1.10.0")
    assert parse_version("1.0.0-rc.1") < parse_version("1.0.0")
    assert bump_version("1.2.3", "patch") == "1.2.4"
    assert bump_version("1.2.3", "minor") == "1.3.0"
    assert bump_version("1.2.3", "major") == "2.0.0"
    assert is_semver("0.1.0") and not is_semver("1.0")
    with pytest.raises(SkillError):
        bump_version("1.0.0", "huge")
    with pytest.raises(SkillError):
        parse_version("one")


def test_slugify():
    assert slugify("My Great Skill!") == "my-great-skill"
    assert slugify("***") == "skill"
    assert len(slugify("x" * 100)) == 64


@pytest.mark.parametrize("bad", ["../x", "/etc/passwd", "C:/x", "a/../../b", ""])
def test_safe_rel_rejects(bad):
    with pytest.raises(SkillError):
        safe_rel(bad)


def test_safe_rel_backslashes():
    assert safe_rel("scripts\\run.py").as_posix() == "scripts/run.py"


def test_write_and_read_dir(tmp_path, skill):
    dest = write_skill_dir(skill, tmp_path / "demo-skill")
    assert (dest / "SKILL.md").read_text(encoding="utf-8").startswith("---\nname: demo-skill")
    again = read_skill_dir(dest)
    assert diff_fields(skill, again) == []
    if POSIX:
        assert again.executable == {"scripts/run.sh"}


def test_read_dir_skips_junk_and_names_from_folder(tmp_path):
    folder = tmp_path / "cool-thing@1.0.0"
    (folder / "__pycache__").mkdir(parents=True)
    (folder / "__pycache__" / "x.pyc").write_bytes(b"x")
    (folder / "skill.md").write_text("---\ndescription: d\n---\nbody", encoding="utf-8")
    s = read_skill_dir(folder / "skill.md")
    assert s.name == "cool-thing"
    assert s.files == {}


def test_read_dir_missing(tmp_path):
    with pytest.raises(SkillError):
        read_skill_dir(tmp_path)
