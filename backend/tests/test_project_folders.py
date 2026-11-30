import json
import os
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app import fonts, projects
from app.main import app
from conftest import SAMPLES, make_project_from_pdf

ROOT = Path(__file__).resolve().parents[2]


def test_project_folder_named_after_project_and_unique():
    a = projects.create_project("Robotics Workshop 2026")
    b = projects.create_project("Robotics Workshop 2026")
    da, db = projects.project_dir(a["id"]), projects.project_dir(b["id"])
    assert da.name == "Robotics_Workshop_2026" and db.name == "Robotics_Workshop_2026_2"
    assert (da / ".csproject").read_text() == a["id"]
    assert {p["id"] for p in projects.list_projects()} >= {a["id"], b["id"]}


def test_folder_follows_rename_and_fonts_stay_valid():
    p, d = make_project_from_pdf((SAMPLES / "sample_certificate.pdf").read_bytes())
    ids_before = list(p.get("projectFontIds") or [])
    projects.register_existing_fonts(d, p)
    ids_before = p["projectFontIds"]
    p["name"] = "IRIV PiControl Train-the-Trainer"
    projects.save_project(p["id"], p)
    d2 = projects.project_dir(p["id"])
    assert d2.name == "IRIV_PiControl_Train-the-Trainer" and not d.exists()
    loaded = projects.load_project(p["id"])
    projects.register_existing_fonts(d2, loaded)
    assert loaded["projectFontIds"] == ids_before          # font ids don't depend on the folder
    for fid in loaded["projectFontIds"]:
        assert Path(fonts.get_entry(fid)["path"]).exists()


def test_delete_project_removes_folder():
    p = projects.create_project("To be deleted")
    d = projects.project_dir(p["id"])
    projects.delete_project(p["id"])
    assert not d.exists()


def test_legacy_projects_are_moved(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy"
    old = legacy / "pabc123"
    old.mkdir(parents=True)
    (old / "project.json").write_text(json.dumps({"id": "pabc123", "name": "Old Workshop"}))
    monkeypatch.setattr(projects, "LEGACY_PROJECTS_DIR", legacy)
    assert projects.migrate_legacy_projects() == 1
    d = projects.project_dir("pabc123")
    assert d.name == "Old_Workshop" and d.parent == projects.PROJECTS_DIR and not old.exists()


def test_default_export_goes_to_project_subfolder():
    c = TestClient(app, base_url="http://127.0.0.1")
    p, d = make_project_from_pdf((SAMPLES / "sample_certificate.pdf").read_bytes())
    p["name"] = "Export Folder Test"
    p["participants"] = [{"uid": "r1", "name": "ALI", "idNumber": "010203-04-5678", "extra": {}, "certNo": "C1", "overrides": {}, "flags": []}]
    j = c.post(f"/api/projects/{p['id']}/export", json={"project": p, "settings": {"mode": "single"}}).json()
    while j["status"] in ("queued", "running"):
        time.sleep(0.05)
        j = c.get(f"/api/jobs/{j['id']}").json()
    from app.config import output_dir
    assert Path(j["result"]["folder"]) == output_dir() / "Export_Folder_Test"
    loc = c.get(f"/api/projects/{p['id']}/location").json()
    assert loc["folder"].endswith("Export_Folder_Test")


def test_defaults_are_inside_app_folder(tmp_path):
    """Without overrides, projects and exports live in <app>/projects and <app>/exports."""
    created = [d for d in (ROOT / "projects", ROOT / "exports") if not d.exists()]
    env = {k: v for k, v in os.environ.items() if not k.startswith("CS_")}
    env.update({"HOME": str(tmp_path), "LOCALAPPDATA": str(tmp_path), "XDG_DATA_HOME": str(tmp_path)})
    out = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'backend'); from app import config; "
                          "print(config.PROJECTS_DIR); print(config.load_settings()['outputDir'])"],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    try:
        lines = out.stdout.strip().splitlines()
        assert Path(lines[0]) == ROOT / "projects" and Path(lines[1]) == ROOT / "exports", out.stderr
    finally:
        for d in created:
            try:
                d.rmdir()
            except OSError:
                pass


def test_gitignore_lists_folders():
    gi = (ROOT / ".gitignore").read_text()
    assert "/projects/" in gi and "/exports/" in gi
