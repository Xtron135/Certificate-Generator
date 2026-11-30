"""Automatic shutdown when the app is no longer open in any browser tab.

Every open tab sends a heartbeat (POST /api/heartbeat) and, when it is closed, a goodbye beacon
(POST /api/bye). When no tab is left the server waits a short grace period (so a page reload or
a quick re-open keeps it alive) and then stops itself. Running exports are always allowed to finish.

* Tab closed normally            -> stops ~10 s later
* Browser crashed / tab vanished -> stops after the heartbeat timeout (default 10 min, generous because
                                    browsers slow down timers in background tabs)
* Launched but never opened      -> stops after the start-up grace period (default 15 min)
* Computer shut down             -> the operating system ends the process
"""
from __future__ import annotations

import os
import threading
import time
from typing import Callable

from .config import load_settings
from .util import log


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


class Watchdog:
    def __init__(self, stop: Callable[[], None], busy: Callable[[], bool] = lambda: False,
                 idle_grace: float | None = None, stale_after: float | None = None,
                 startup_grace: float | None = None, interval: float = 1.0,
                 enabled: Callable[[], bool] | None = None):
        self.stop = stop
        self.busy = busy
        self.idle_grace = idle_grace if idle_grace is not None else _env_float("CS_IDLE_GRACE", 10)
        self.stale_after = stale_after if stale_after is not None else _env_float("CS_HEARTBEAT_TIMEOUT", 600)
        self.startup_grace = startup_grace if startup_grace is not None else _env_float("CS_STARTUP_GRACE", 900)
        self.interval = interval
        self.enabled = enabled or (lambda: bool(load_settings().get("autoStop", True)) and not os.environ.get("CS_NO_AUTOSTOP"))
        self.clients: dict[str, float] = {}
        self.started = time.monotonic()
        self.last_active = self.started
        self.ever_connected = False
        self.stopped = False
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._enabled_cache = (0.0, True)

    # ---------------------------------------------------------------- events from the browser
    def heartbeat(self, client_id: str) -> None:
        with self._lock:
            self.clients[client_id[:64]] = time.monotonic()
            self.ever_connected = True
            self.last_active = time.monotonic()

    def bye(self, client_id: str) -> None:
        with self._lock:
            self.clients.pop(client_id[:64], None)
            self.last_active = time.monotonic()
        log.info("browser tab closed (%d tab(s) still open)", len(self.clients))

    # ---------------------------------------------------------------- decision logic
    def _is_enabled(self) -> bool:
        t, v = self._enabled_cache
        now = time.monotonic()
        if now - t > 5:
            try:
                v = self.enabled()
            except Exception:
                v = True
            self._enabled_cache = (now, v)
        return v

    def should_stop(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            for cid, seen in list(self.clients.items()):
                if now - seen > self.stale_after:
                    del self.clients[cid]
                    self.last_active = max(self.last_active, seen)
            if self.clients:
                return False
            if self.ever_connected:
                idle = now - self.last_active
                return idle > self.idle_grace
            return now - self.started > self.startup_grace

    def check(self) -> bool:
        """Run one watchdog step. Returns True if the server was asked to stop."""
        if self.stopped or not self._is_enabled():
            return False
        if self.should_stop() and not self.busy():
            self.stopped = True
            log.info("no open Certificate Studio tab – stopping automatically")
            self.stop()
            return True
        return False

    def _loop(self) -> None:
        while not self.stopped:
            time.sleep(self.interval)
            try:
                self.check()
            except Exception:  # pragma: no cover - never let the watchdog crash the app
                log.exception("watchdog error")

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name="auto-stop")
        self._thread.start()


watchdog: Watchdog | None = None
