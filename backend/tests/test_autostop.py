import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from app.lifecycle import Watchdog

ROOT = Path(__file__).resolve().parents[1]


class Stopper:
    def __init__(self):
        self.called = 0

    def __call__(self):
        self.called += 1


def make(**kw):
    s = Stopper()
    w = Watchdog(stop=s, enabled=lambda: True, **kw)
    return w, s


def test_stops_after_last_tab_closes():
    w, s = make(idle_grace=0.2, stale_after=60, startup_grace=60)
    w.heartbeat("a")
    w.heartbeat("b")
    w.bye("a")
    assert not w.check()                   # tab b still open
    w.bye("b")
    assert not w.check()                   # grace period (page reload)
    time.sleep(0.3)
    assert w.check() and s.called == 1


def test_reload_within_grace_keeps_running():
    w, s = make(idle_grace=0.3, stale_after=60, startup_grace=60)
    w.heartbeat("old")
    w.bye("old")
    time.sleep(0.1)
    w.heartbeat("new")                     # reloaded page registers again
    time.sleep(0.4)
    assert not w.check() and s.called == 0


def test_stale_tab_times_out():
    w, s = make(idle_grace=0.1, stale_after=0.3, startup_grace=60)
    w.heartbeat("crashed")
    assert not w.check()
    time.sleep(0.5)
    assert w.check()


def test_startup_grace_when_never_opened():
    w, s = make(idle_grace=0.1, stale_after=60, startup_grace=0.3)
    assert not w.check()
    time.sleep(0.4)
    assert w.check()


def test_waits_for_running_export():
    s = Stopper()
    busy = {"v": True}
    w = Watchdog(stop=s, busy=lambda: busy["v"], enabled=lambda: True, idle_grace=0, stale_after=60, startup_grace=0)
    time.sleep(0.05)
    assert not w.check()
    busy["v"] = False
    assert w.check()


def test_disabled_setting():
    s = Stopper()
    w = Watchdog(stop=s, enabled=lambda: False, idle_grace=0, startup_grace=0)
    time.sleep(0.05)
    assert not w.check() and s.called == 0


def _post(url, data):
    req = urllib.request.Request(url, data=json.dumps(data).encode(), method="POST", headers={"Content-Type": "text/plain"})
    return urllib.request.urlopen(req, timeout=3).read()


def test_launcher_stops_when_tab_closes(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    env = {**os.environ, "CS_DATA_DIR": str(tmp_path / "data"), "CS_IDLE_GRACE": "1", "CS_STARTUP_GRACE": "60"}
    env.pop("CS_NO_AUTOSTOP", None)
    proc = subprocess.Popen([sys.executable, str(ROOT / "launcher.py"), "--no-browser", "--port", str(port)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/health", timeout=0.5)
                break
            except Exception:
                time.sleep(0.1)
        _post(base + "/api/heartbeat", {"clientId": "tab1"})
        time.sleep(2.5)
        assert proc.poll() is None, "must keep running while a tab is open"
        _post(base + "/api/bye", {"clientId": "tab1"})      # what navigator.sendBeacon sends on tab close
        proc.wait(timeout=15)
        assert proc.returncode == 0
        assert not (tmp_path / "data" / "instance.json").exists()
    finally:
        if proc.poll() is None:
            proc.kill()


def test_launcher_stops_if_never_opened(tmp_path):
    env = {**os.environ, "CS_DATA_DIR": str(tmp_path / "data"), "CS_STARTUP_GRACE": "2"}
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    proc = subprocess.Popen([sys.executable, str(ROOT / "launcher.py"), "--no-browser", "--port", str(port)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        proc.wait(timeout=20)
        assert proc.returncode == 0
    finally:
        if proc.poll() is None:
            proc.kill()
