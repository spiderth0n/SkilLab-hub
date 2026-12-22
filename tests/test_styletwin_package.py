"""Style-twin custom package flow (skeleton): local draft only."""

from __future__ import annotations

import json

import yaml
from typer.testing import CliRunner

from skillab_hub.cli import app
from skillab_hub.styletwin_package import SAMPLE_REQUEST, build_draft


def test_build_draft_writes_local_files(tmp_path):
    res = build_draft(tmp_path, SAMPLE_REQUEST["selected_skills"], SAMPLE_REQUEST["style_profile"])
    d = tmp_path / "my-style-twin"
    md = (d / "SKILL.md").read_text()
    assert md.startswith("---\nname: my-style-twin") and "snake_case" in md and "- style-coder" in md
    y = yaml.safe_load((d / "skill.yaml").read_text())
    assert y["id"] == "my-style-twin" and y["draft"] is True and y["selected_skills"] == ["style-coder", "style-reviewer"]
    assert res["published"] is False and "paused" in res["note"]


def test_cli_sample_and_request_file(tmp_path):
    r = CliRunner().invoke(app, ["--json", "style-twin-draft", "--out", str(tmp_path / "a")])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["published"] is False
    req = tmp_path / "req.json"
    req.write_text(json.dumps({"selected_skills": ["prompt-cleaner"], "style_profile": {"profile_id": "sp-x"},
                               "name": "Satya Twin"}))
    r = CliRunner().invoke(app, ["style-twin-draft", "--request", str(req), "--out", str(tmp_path / "b")])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "b" / "satya-twin" / "skill.yaml").exists()
    assert "Next:" in r.output


def test_no_skills_rejected(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        build_draft(tmp_path, [], {})
