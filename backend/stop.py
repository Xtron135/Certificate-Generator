"""Stop a running Certificate Studio instance.

Normally not needed: the app stops itself when its browser tab is closed, or use Menu -> Stop server.
Manual use:  .venv\\Scripts\\python backend\\stop.py   (Linux: .venv/bin/python backend/stop.py)
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import HOST, INSTANCE_FILE  # noqa: E402


def main() -> int:
    try:
        info = json.loads(INSTANCE_FILE.read_text("utf-8"))
    except Exception:
        print("Certificate Studio is not running.")
        return 0
    port, pid = info.get("port"), info.get("pid")
    try:
        req = urllib.request.Request(f"http://{HOST}:{port}/api/shutdown", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
        for _ in range(50):
            time.sleep(0.1)
            if not INSTANCE_FILE.exists():
                break
        print("Certificate Studio stopped.")
        return 0
    except Exception:
        pass
    if pid:
        try:
            os.kill(int(pid), signal.SIGTERM)
            print("Certificate Studio stopped.")
        except Exception:
            print("Certificate Studio does not appear to be running.")
    try:
        INSTANCE_FILE.unlink()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
