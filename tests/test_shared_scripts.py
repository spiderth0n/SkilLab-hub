"""Balance is shared with the SKILLS catalog and the Router. When a sibling checkout is there, the copies must agree."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OURS = ROOT / "src/skillab_hub/balance.py"


@pytest.mark.parametrize("env, folders, inside", [
    ("SKILLAB_SKILLS_PATH", ("skills", "SKILLS", "SkilLab-SKILLS"), "skills/architecture/solution/balance/scripts/balance.py"),
    ("SKILLAB_ROUTER_PATH", ("router", "Router", "SkilLab-Router"), "src/skillab_router/balance.py"),
])
def test_same_balance_script(env, folders, inside):
    places = [Path(os.environ[env])] if os.environ.get(env) else [ROOT.parent / f for f in folders]
    found = [p / inside for p in places if (p / inside).is_file()]
    if not found:
        pytest.skip(f"no checkout (set {env})")
    theirs = found[0].read_text(encoding="utf-8").removeprefix("#!/usr/bin/env python3\n")
    assert theirs == OURS.read_text(encoding="utf-8").removeprefix("#!/usr/bin/env python3\n")
