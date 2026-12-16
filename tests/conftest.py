from __future__ import annotations

import os
from pathlib import Path

import pytest

from skillab_hub.core import Hub
from skillab_hub.model import Skill

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "skills"
POSIX = os.name != "nt"


def make_skill(**kw) -> Skill:
    base = dict(
        name="demo-skill",
        description="Convert demo files into reports. Use when the user asks for a demo report.",
        body="# Demo\n\n## Steps\n\n1. Run `scripts/run.sh`.\n2. Read [the guide](references/guide.md).\n\n```bash\n# not a heading\n```",
        version="1.2.3",
        tags=["demo", "reports"],
        extra={"license": "MIT", "allowed-tools": "Bash Read", "metadata": {"author": "me"}},
        files={
            "scripts/run.sh": b"#!/bin/sh\necho hi\n",
            "references/guide.md": b"# Guide\n",
            "assets/logo.bin": bytes(range(256)),
        },
        executable={"scripts/run.sh"},
    )
    base.update(kw)
    return Skill(**base)


@pytest.fixture
def skill() -> Skill:
    return make_skill()


@pytest.fixture
def hub(tmp_path) -> Hub:
    return Hub(tmp_path / "home")


@pytest.fixture
def loaded(tmp_path) -> Hub:
    h = Hub(tmp_path / "lib")
    h.add(EXAMPLES)
    return h
