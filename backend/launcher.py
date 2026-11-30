"""Certificate Studio launcher.

* Detects an already-running instance (via instance.json + /api/health) and just opens the browser.
* Otherwise picks a free port on 127.0.0.1, starts the server, waits until it answers and opens
  the default browser exactly once.

Usage:  python backend/launcher.py [--no-browser] [--port 8765]
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import APP_ID, DEFAULT_PORT, HOST, INSTANCE_FILE  # noqa: E402


def _health(port: int, timeout: float = 1.0) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/health", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
            return data if data.get("app") == APP_ID else None
    except Exception:
        return None


def running_instance() -> dict | None:
    try:
        info = json.loads(INSTANCE_FILE.read_text("utf-8"))
    except Exception:
        return None
    port = int(info.get("port", 0))
    if port and _health(port):
        return info
    return None


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if not sys.platform.startswith("win"):
            # ignore sockets lingering in TIME_WAIT after a recent shutdown (uvicorn does the same)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
            return True
        except OSError:
            return False


def choose_port(preferred: int) -> int:
    for p in [preferred] + list(range(preferred + 1, preferred + 30)):
        if _port_free(p):
            return p
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def open_browser(url: str) -> None:
    try:
        webbrowser.open(url, new=2)
    except Exception:
        pass
    print(f"\n  If your browser did not open, go to:  {url}\n", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--port", type=int, default=int(os.environ.get("CS_PORT", DEFAULT_PORT)))
    args = ap.parse_args()

    inst = running_instance()
    if inst:
        url = f"http://{HOST}:{inst['port']}/"
        print(f"Certificate Studio is already running (port {inst['port']}). Opening it…", flush=True)
        if not args.no_browser:
            open_browser(url)
        return 0

    port = choose_port(args.port)
    if port != args.port:
        print(f"Port {args.port} is busy; using port {port} instead.", flush=True)
    url = f"http://{HOST}:{port}/"

    try:
        import uvicorn
        from app.main import app
        from app import fonts
    except ImportError as exc:
        print("ERROR: Required Python packages are missing:", exc)
        print("Run the start script again so it can install them.")
        return 2

    config = uvicorn.Config(app, host=HOST, port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    app.state.server = server

    from app import export, lifecycle, projects
    try:
        n = projects.migrate_legacy_projects()
        if n:
            print(f"Moved {n} existing project(s) into {projects.PROJECTS_DIR}", flush=True)
    except Exception as exc:  # never block start-up
        print("Note: could not move old projects:", exc, flush=True)
    lifecycle.watchdog = lifecycle.Watchdog(stop=lambda: setattr(server, "should_exit", True), busy=export.any_running)

    def after_start():
        for _ in range(300):
            if _health(port, 0.5):
                INSTANCE_FILE.write_text(json.dumps({"port": port, "pid": os.getpid(), "url": url}), "utf-8")
                print("=" * 60, flush=True)
                print(f"  Certificate Studio is running at {url}", flush=True)
                print("  Keep this window open while you use the app.", flush=True)
                print("  It stops by itself a few seconds after you close the browser tab.", flush=True)
                print("=" * 60, flush=True)
                if not args.no_browser:
                    open_browser(url)
                threading.Thread(target=fonts.scan, daemon=True).start()
                lifecycle.watchdog.start()
                return
            time.sleep(0.1)
        print("ERROR: The server did not start in time. See the log file for details.", flush=True)

    threading.Thread(target=after_start, daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            info = json.loads(INSTANCE_FILE.read_text("utf-8"))
            if info.get("pid") == os.getpid():
                INSTANCE_FILE.unlink()
        except Exception:
            pass
        print("Certificate Studio stopped.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
