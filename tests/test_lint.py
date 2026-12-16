from __future__ import annotations

import pytest
from conftest import EXAMPLES, POSIX, make_skill

from skillab_hub.lint import keywords, lint_path, lint_skill, suggest_description, summarize


def codes(skill, **kw):
    return {i.code for i in lint_skill(skill, **kw)}


def test_clean_skill(skill):
    assert lint_skill(skill, "demo-skill", check_exec=True) == []


def test_missing_fields():
    assert {"E002", "E003"} <= codes(make_skill(name="", description=""))


def test_bad_name_and_version():
    assert "E004" in codes(make_skill(name="Bad_Name"))
    assert "E007" in codes(make_skill(version="1.0"))


def test_folder_mismatch():
    assert "W106" in codes(make_skill(), folder_name="other")
    assert "W106" not in codes(make_skill(), folder_name="demo-skill@1.0.0")


def test_description_rules():
    assert "W101" in codes(make_skill(description="Short. Use when x."))
    assert "E005" in codes(make_skill(description="x " * 600))
    assert "W102" in codes(make_skill(description="Helps with various documents. Use when the user asks for docs."))
    assert "W103" in codes(make_skill(description="Converts spreadsheets into charts and tables for reports."))
    assert "W109" in codes(make_skill(description="I can convert spreadsheets into charts. Use when asked for charts."))


def test_vague_word_boundaries():
    assert "W102" not in codes(make_skill(description="Extract stuffing recipes from PDFs. Use when cooking."))


def test_body_rules():
    assert "W104" in codes(make_skill(body=""))
    assert "W107" in codes(make_skill(body="line\n" * 600))


def test_broken_references():
    s = make_skill(body="See [x](references/missing.md), `scripts/gone.py`, [web](https://e.com) and `scripts/run.sh` and [g](references/guide.md#top) and [dir](references/)")
    found = [i for i in lint_skill(s) if i.code == "E006"]
    assert sorted(i.message.split(": ")[1] for i in found) == ["references/missing.md", "scripts/gone.py"]


def test_scripts_shebang_and_exec():
    s = make_skill(files={"scripts/a.py": b"print(1)\n", "scripts/b.sh": b"#!/bin/sh\n"}, executable=set(), body="Body text long enough.")
    c = codes(s, check_exec=True)
    assert "W108" in c and "W105" in c
    assert "W105" not in codes(s, check_exec=False)


def test_lint_path(tmp_path):
    skill, issues = lint_path(EXAMPLES / "misc-helper")
    assert skill.name == "misc-helper"
    assert {"W101", "W102", "W103", "E006"} <= {i.code for i in issues}
    none, issues = lint_path(tmp_path)
    assert none is None and issues[0].code == "E001"


@pytest.mark.parametrize("name", ["pdf-tools", "commit-message-writer", "csv-analyzer"])
def test_examples_clean(name):
    _, issues = lint_path(EXAMPLES / name, check_exec=POSIX)
    assert [i for i in issues if i.severity != "info"] == []


def test_summarize():
    s = summarize(lint_skill(make_skill(name="", description="")))
    assert s["errors"] == 2 and not s["ok"]


def test_suggest_description_adds_trigger():
    s = make_skill(description="Helps with various stuff", tags=["invoices", "billing"])
    out = suggest_description(s)
    assert "Use when" in out
    assert "various" not in out and "stuff" not in out
    assert "invoices" in out
    assert "W103" not in codes(make_skill(description=out))


def test_suggest_description_keeps_existing_trigger():
    s = make_skill(description="Render charts. Use when the user wants a chart")
    assert suggest_description(s) == "Render charts. Use when the user wants a chart."


def test_keywords_prefers_tags():
    s = make_skill(tags=["alpha"], body="# Invoices\n\ninvoices invoices totals")
    kw = keywords(s)
    assert kw[0] == "alpha" and "invoices" in kw
