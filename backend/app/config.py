"""Paths, constants and persistent user settings for Certificate Studio."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

APP_NAME = "Certificate Studio"
APP_ID = "certificate-studio"
APP_VERSION = "1.0.0"

APP_ROOT = Path(__file__).resolve().parents[2]          # repository root
BACKEND_ROOT = APP_ROOT / "backend"
FRONTEND_DIST = APP_ROOT / "frontend" / "dist"
BUNDLED_FONTS_DIR = APP_ROOT / "fonts"
SAMPLES_DIR = APP_ROOT / "samples"

DEFAULT_PORT = 8765
HOST = "127.0.0.1"

MAX_PDF_BYTES = 200 * 1024 * 1024
MAX_SHEET_BYTES = 50 * 1024 * 1024
MAX_IMAGE_BYTES = 40 * 1024 * 1024
MAX_FONT_BYTES = 30 * 1024 * 1024
MAX_PROJECT_BYTES = 500 * 1024 * 1024


def _default_data_dir() -> Path:
    env = os.environ.get("CS_DATA_DIR")
    if env:
        return Path(env)
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "CertificateStudio"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CertificateStudio"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "certificate-studio"


def _legacy_output_dir() -> Path:
    """Default export folder of earlier versions (Documents/Certificate Studio/Exports)."""
    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home()
    return docs / "Certificate Studio" / "Exports"


def _writable(preferred: Path, fallback: Path) -> Path:
    """Use ``preferred`` if it can be created and written, otherwise ``fallback``."""
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return preferred
    except OSError:
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


DATA_DIR = _default_data_dir()
LEGACY_PROJECTS_DIR = DATA_DIR / "projects"
# Projects and exports live inside the application (GitHub) folder: <app>/projects and <app>/exports.
# Both folders are listed in .gitignore. Environment variables override them (used by the tests).
_isolated = bool(os.environ.get("CS_DATA_DIR"))
if os.environ.get("CS_PROJECTS_DIR"):
    PROJECTS_DIR = Path(os.environ["CS_PROJECTS_DIR"])
elif _isolated:
    PROJECTS_DIR = DATA_DIR / "projects"
else:
    PROJECTS_DIR = _writable(APP_ROOT / "projects", LEGACY_PROJECTS_DIR)


def _default_output_dir() -> Path:
    env = os.environ.get("CS_OUTPUT_DIR")
    if env:
        return Path(env)
    if _isolated:
        return DATA_DIR / "exports"
    return _writable(APP_ROOT / "exports", _legacy_output_dir())
LIBRARY_DIR = DATA_DIR / "library"
USER_FONTS_DIR = DATA_DIR / "fonts"
LOG_DIR = DATA_DIR / "logs"
TMP_DIR = DATA_DIR / "tmp"
SETTINGS_FILE = DATA_DIR / "settings.json"
INSTANCE_FILE = DATA_DIR / "instance.json"
FONT_INDEX_FILE = DATA_DIR / "font_index.json"
VERIFY_FILE = DATA_DIR / "verification_register.json"

for _d in (DATA_DIR, PROJECTS_DIR, LIBRARY_DIR, USER_FONTS_DIR, LOG_DIR, TMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DEFAULT_SETTINGS: dict[str, Any] = {
    "outputDir": str(_default_output_dir()),
    "autosave": True,
    "autoStop": True,
    "autosaveParticipants": True,
    "theme": "light",
    "ai": {
        "provider": "none",              # none | ollama | openai_compatible
        "ollamaUrl": "http://127.0.0.1:11434",
        "ollamaModel": "",
        "cloudBaseUrl": "",
        "cloudApiKey": "",
        "cloudModel": "",
        "cloudConsent": False,
    },
    "ocr": {"tesseractPath": "", "languages": "eng"},
    "exportPresets": [
        {"id": "single-hq", "name": "Single PDF – high quality", "builtin": True,
         "settings": {"mode": "single", "quality": "high", "dpi": 300, "embedFonts": True}},
        {"id": "zip-individual", "name": "Individual PDFs (ZIP)", "builtin": True,
         "settings": {"mode": "zip", "quality": "high", "dpi": 300, "filenamePattern": "{NAME}_{ID_NUMBER}"}},
        {"id": "small", "name": "Smaller file size", "builtin": True,
         "settings": {"mode": "single", "quality": "small", "dpi": 150, "embedFonts": True}},
    ],
}

_settings_lock = threading.Lock()


def _merge(default: dict, current: dict) -> dict:
    out = dict(default)
    for k, v in current.items():
        if isinstance(v, dict) and isinstance(default.get(k), dict):
            out[k] = _merge(default[k], v)
        else:
            out[k] = v
    return out


def load_settings() -> dict[str, Any]:
    with _settings_lock:
        if SETTINGS_FILE.exists():
            try:
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                # settings saved by older versions still point at the old default export folder
                if data.get("outputDir") and Path(data["outputDir"]) == _legacy_output_dir():
                    data["outputDir"] = DEFAULT_SETTINGS["outputDir"]
                return _merge(DEFAULT_SETTINGS, data)
            except Exception:
                pass
        return json.loads(json.dumps(DEFAULT_SETTINGS))


def save_settings(data: dict[str, Any]) -> dict[str, Any]:
    merged = _merge(DEFAULT_SETTINGS, data)
    with _settings_lock:
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        os.replace(tmp, SETTINGS_FILE)
    return merged


def output_dir() -> Path:
    p = Path(load_settings().get("outputDir") or _default_output_dir())
    p.mkdir(parents=True, exist_ok=True)
    return p
