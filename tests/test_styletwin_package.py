"""Style-twin custom package flow (skeleton): local draft only."""

from __future__ import annotations

import json

import pytest
import yaml
from typer.testing import CliRunner

from skillab_hub.cli import app
from skillab_hub.styletwin_package import SAMPLE_REQUEST, build_draft

CHECKED = {"delay_ms": 800, "skill_tiers": SAMPLE_REQUEST["skill_tiers"]}


@pytest.fixture(autouse=True)
def _own_config(monkeypatch, tmp_path):
    monkeypatch.setenv("SKILLAB_BALANCE_CONFIG", str(tmp_path / "balance.json"))


def test_build_draft_writes_local_files(tmp_path):
    res = build_draft(tmp_path, SAMPLE_REQUEST["selected_skills"], SAMPLE_REQUEST["style_profile"], **CHECKED)
    d = tmp_path / "my-style-twin"
    md = (d / "SKILL.md").read_text()
    assert md.startswith("---\nname: my-style-twin") and "snake_case" in md and "- commit-craft" in md
    y = yaml.safe_load((d / "skill.yaml").read_text())
    assert y["id"] == "my-style-twin" and y["draft"] is True and y["selected_skills"] == SAMPLE_REQUEST["selected_skills"]
    assert y["delay_ms"] == res["delay_ms"] == 800 and "Wait 800 ms before each reply" in md
    assert res["published"] is False and "paused" in res["note"]


def test_cli_sample_and_request_file(tmp_path):
    r = CliRunner().invoke(app, ["--json", "style-twin-draft", "--out", str(tmp_path / "a")])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["published"] is False
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"selected_skills": ["namekit"], "style_profile": {"profile_id": "sp-x"},
                               "skill_tiers": {"namekit": "coding"}, "delay_ms": 500,
                               "name": "Satya Twin"}))
    r = CliRunner().invoke(app, ["style-twin-draft", "--request", str(req), "--out", str(tmp_path / "b")])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "b" / "satya-twin" / "skill.yaml").exists()
    assert "Next:" in r.output


def test_no_skills_rejected(tmp_path):
    with pytest.raises(ValueError):
        build_draft(tmp_path, [], {}, **CHECKED)


@pytest.mark.parametrize("delay", [None, 0, -5, "soon", True])
def test_no_draft_without_a_delay(tmp_path, delay):
    with pytest.raises(ValueError, match="delay"):
        build_draft(tmp_path, ["namekit"], {}, delay_ms=delay, skill_tiers={"namekit": "coding"})
    assert not (tmp_path / "my-style-twin").exists()


def test_no_draft_for_a_lopsided_mix(tmp_path):
    ids = ["commit-craft", "tidy-comments", "namekit"]
    tiers = dict.fromkeys(ids, "coding")
    with pytest.raises(ValueError, match="Too far off balance: 3 of 3 skills are coding"):
        build_draft(tmp_path, ids, {}, delay_ms=800, skill_tiers=tiers)
    with pytest.raises(ValueError, match="no tier given for namekit"):
        build_draft(tmp_path, ids, {}, delay_ms=800, skill_tiers={i: "coding" for i in ids[:2]})
    assert not (tmp_path / "my-style-twin").exists()
    loose = {"max_share": 1, "refuse_skew": 1}
    res = build_draft(tmp_path, ids, {}, delay_ms=800, skill_tiers=tiers, balance_overrides=loose)
    assert res["balance"]["verdict"] == "flag"


def test_cli_refuses_with_a_clear_error(tmp_path, monkeypatch):
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"selected_skills": ["a", "b"], "skill_tiers": {"a": "coding", "b": "coding"}, "style_profile": {}}))
    args = ["style-twin-draft", "--request", str(req), "--out", str(tmp_path / "d")]
    r = CliRunner().invoke(app, args)
    assert r.exit_code == 2 and "Swap 1 coding for 1 handy" in r.output
    monkeypatch.setenv("SKILLAB_BALANCE", "off")  # the switch is for routing; the package check stays on
    assert CliRunner().invoke(app, [*args, "--delay-ms", "500"]).exit_code == 2
    r = CliRunner().invoke(app, [*args, "--balance", "max_share=1", "--balance", "refuse_skew=1"])
    assert r.exit_code == 2 and "no delay is configured" in r.output
    r = CliRunner().invoke(app, [*args, "--balance", "max_share=1", "--balance", "refuse_skew=1", "--delay-ms", "500"])
    assert r.exit_code == 0, r.output
