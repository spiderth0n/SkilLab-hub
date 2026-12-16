from __future__ import annotations

import json

from conftest import EXAMPLES

from skillab_hub.formats import FORMATS
from skillab_hub.site import build_examples_site, build_site


def test_build_examples_site(tmp_path):
    out = tmp_path / "site"
    res = build_examples_site(EXAMPLES, out)
    assert res["skills"] == 4 and res["suggestions"]
    for name in ["index.html", "app.js", "style.css", "sw.js", "manifest.webmanifest", "icon.svg", "icon-192.png",
                 "icon-512.png", ".nojekyll", "data/index.json", "data/skills/pdf-tools.json"]:
        assert (out / name).is_file(), name
    html = (out / "index.html").read_text(encoding="utf-8")
    assert 'name="viewport"' in html and 'rel="manifest"' in html and "{{TITLE}}" not in html
    manifest = json.loads((out / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone" and len(manifest["icons"]) == 3
    assert (out / "icon-192.png").read_bytes().startswith(b"\x89PNG")


def test_service_worker_precaches_everything(tmp_path):
    out = tmp_path / "site"
    build_examples_site(EXAMPLES, out)
    sw = (out / "sw.js").read_text(encoding="utf-8")
    assert "__ASSETS__" not in sw and "__VERSION__" not in sw
    start = sw.index("var ASSETS = ") + len("var ASSETS = ")
    assets = json.loads(sw[start: sw.index(";", start)])
    for rel in assets:
        assert rel == "./" or (out / rel).is_file(), rel
    assert "data/skills/csv-analyzer.json" in assets


def test_data_files(tmp_path):
    out = tmp_path / "site"
    build_examples_site(EXAMPLES, out)
    index = json.loads((out / "data" / "index.json").read_text(encoding="utf-8"))
    assert [s["name"] for s in index["skills"]] == ["commit-message-writer", "csv-analyzer", "misc-helper", "pdf-tools"]
    assert index["suggestions"] and "pdf" in index["tags"] and len(index["formats"]) == len(FORMATS)
    pdf = json.loads((out / "data" / "skills" / "pdf-tools.json").read_text(encoding="utf-8"))
    assert [v["version"] for v in pdf["versions"]] == ["1.0.0", "1.1.0"]
    assert set(pdf["exports"]) == set(FORMATS)
    assert "1.0.0..1.1.0" in pdf["diffs"] and pdf["diffs"]["1.0.0..1.1.0"]["patch"]
    assert pdf["suggestions"]
    misc = json.loads((out / "data" / "skills" / "misc-helper.json").read_text(encoding="utf-8"))
    assert misc["versions"][0]["suggested_description"]


def test_build_from_library(loaded, tmp_path):
    res = build_site(loaded, tmp_path / "lib-site", title="My skills")
    assert res["skills"] == 4
    assert "<title>My skills</title>" in (tmp_path / "lib-site" / "index.html").read_text(encoding="utf-8")


def test_empty_library_site(hub, tmp_path):
    assert build_site(hub, tmp_path / "empty")["skills"] == 0


def test_app_js_has_chips_and_offline():
    from importlib import resources

    js = resources.files("skillab_hub").joinpath("web/app.js").read_text(encoding="utf-8")
    assert "setChips" in js and "serviceWorker" in js and "chipFor" in js
