import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from conftest import SAMPLES

client = TestClient(app, base_url="http://127.0.0.1")


def test_health_and_host_guard():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["app"] == "certificate-studio"
    bad = TestClient(app, base_url="http://evil.example.com")
    assert bad.get("/api/health").status_code == 403


def test_cross_origin_post_blocked():
    r = client.post("/api/projects", json={}, headers={"Origin": "https://evil.example.com"})
    assert r.status_code == 403
    assert client.post("/api/projects", json={}, headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200


def test_full_api_workflow(tmp_path):
    p = client.post("/api/projects", json={"name": "API test"}).json()
    pid = p["id"]
    up = client.post(f"/api/projects/{pid}/template", files={"file": ("cert.pdf", (SAMPLES / "sample_certificate.pdf").read_bytes(), "application/pdf")})
    assert up.status_code == 200 and len(up.json()["source"]["pages"]) == 2
    assert client.get(f"/api/projects/{pid}/source/0.png?zoom=0.2").headers["content-type"] == "image/png"
    an = client.post(f"/api/projects/{pid}/analyze", json={"ocr": False, "names": ["Front", "Back"]}).json()
    assert [pg["name"] for pg in an["pages"]] == ["Front", "Back"]
    parsed = client.post("/api/participants/parse", json={"text": "Ali 010203045678\nSiti 990101011234", "options": {}}).json()
    assert len(parsed["records"]) == 2
    proj = client.get(f"/api/projects/{pid}").json()
    proj["template"] = {"pages": an["pages"]}
    proj["participants"] = parsed["records"]
    assert client.put(f"/api/projects/{pid}", json=proj).status_code == 200
    rem = ",".join(an["pages"][0]["background"]["removed"])
    assert client.get(f"/api/projects/{pid}/background/0.png?scale=0.5&removed={rem}").status_code == 200
    prev = client.post(f"/api/projects/{pid}/preview", json={"project": proj, "index": 1})
    assert prev.headers["content-type"] == "application/pdf" and prev.content.startswith(b"%PDF")
    q = client.post(f"/api/projects/{pid}/qc", json={"project": proj}).json()
    assert q["summary"]["total"] == 2
    job = client.post(f"/api/projects/{pid}/export", json={"project": proj, "settings": {"mode": "zip", "outputDir": str(tmp_path)}}).json()
    for _ in range(200):
        job = client.get(f"/api/jobs/{job['id']}").json()
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert job["status"] == "done"
    dl = client.get(f"/api/jobs/{job['id']}/download")
    assert dl.status_code == 200 and dl.content[:2] == b"PK"

    # bundle round trip
    blob = client.get(f"/api/projects/{pid}/bundle?participants=0").content
    imp = client.post("/api/projects/import", files={"file": ("p.certproj", blob, "application/zip")}).json()
    assert imp["id"] != pid and imp["participants"] == [] and len(imp["template"]["pages"]) == 2
    # library
    lib = client.post("/api/library", json={"projectId": pid, "project": proj, "name": "My template"}).json()
    assert any(t["id"] == lib["id"] for t in client.get("/api/library").json())
    newp = client.post(f"/api/library/{lib['id']}/use").json()
    assert newp["participants"] == [] and newp["template"]["pages"]
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_path_traversal_and_bad_ids():
    assert client.get("/api/projects/..%2F..%2Fetc/assets/x").status_code in (400, 404)
    p = client.post("/api/projects", json={}).json()
    assert client.get(f"/api/projects/{p['id']}/assets/..%2Fproject").status_code in (400, 404)
    assert client.get("/api/samples/..%2F..%2Fbackend%2Fapp%2Fmain.py").status_code in (400, 404)
    assert client.get("/api/fonts/file/..%2F..%2Fx").status_code in (400, 404)


def test_malicious_bundle_rejected_members():
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("project.json", json.dumps({"name": "evil", "template": {"pages": []}, "participants": []}))
        z.writestr("../../evil.txt", "x")
        z.writestr("assets/../../evil2.txt", "x")
    r = client.post("/api/projects/import", files={"file": ("e.certproj", buf.getvalue(), "application/zip")})
    assert r.status_code == 200
    from app.config import DATA_DIR
    assert not (DATA_DIR / "evil.txt").exists() and not (DATA_DIR.parent / "evil.txt").exists()


def test_upload_validation():
    p = client.post("/api/projects", json={}).json()
    r = client.post(f"/api/projects/{p['id']}/template", files={"file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert r.status_code == 400 and "not a PDF" in r.json()["error"]
    r = client.post(f"/api/projects/{p['id']}/assets", files={"file": ("x.png", b"nope", "image/png")})
    assert r.status_code == 400


def test_codes_endpoints():
    m = client.get("/api/codes/qr?text=hello").json()["matrix"]
    assert len(m) == len(m[0]) >= 21
    b = client.get("/api/codes/barcode?text=CERT-0001").json()
    assert b["bars"] and b["total"] > 50


# ----------------------------------------------------------------------------- launcher
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_launcher_single_instance_and_stop(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "CS_DATA_DIR": str(tmp_path / "data"), "CS_OUTPUT_DIR": str(tmp_path / "out")}
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(root / "launcher.py"), "--no-browser", "--port", str(port)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        ok = False
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5) as r:
                    ok = json.loads(r.read())["app"] == "certificate-studio"
                    break
            except Exception:
                time.sleep(0.1)
        assert ok, "server did not start"
        for _ in range(50):
            if (tmp_path / "data" / "instance.json").exists():
                break
            time.sleep(0.1)
        # second launch must detect the running instance and exit immediately
        second = subprocess.run([sys.executable, str(root / "launcher.py"), "--no-browser", "--port", str(port)], env=env,
                                capture_output=True, text=True, timeout=20)
        assert second.returncode == 0 and "already running" in second.stdout
        # port conflict: a different preferred port that is taken by something else is skipped
        stop = subprocess.run([sys.executable, str(root / "stop.py")], env=env, capture_output=True, text=True, timeout=20)
        assert "stopped" in stop.stdout.lower()
        proc.wait(timeout=15)
        assert not (tmp_path / "data" / "instance.json").exists()
    finally:
        if proc.poll() is None:
            proc.kill()


def test_launcher_port_fallback(tmp_path):
    root = Path(__file__).resolve().parents[1]
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    busy = blocker.getsockname()[1]
    env = {**os.environ, "CS_DATA_DIR": str(tmp_path / "data")}
    proc = subprocess.Popen([sys.executable, str(root / "launcher.py"), "--no-browser", "--port", str(busy)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(100):
            f = tmp_path / "data" / "instance.json"
            if f.exists():
                info = json.loads(f.read_text())
                assert info["port"] != busy
                break
            time.sleep(0.1)
        else:
            pytest.fail("launcher did not start on a fallback port")
    finally:
        subprocess.run([sys.executable, str(root / "stop.py")], env=env, capture_output=True, timeout=20)
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        blocker.close()
