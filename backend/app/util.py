"""Shared helpers: ids, safe paths, filename sanitising, friendly errors, logging."""
from __future__ import annotations

import logging
import logging.handlers
import re
import secrets
import unicodedata
from pathlib import Path

from .config import LOG_DIR

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class UserError(Exception):
    """An error with a message that is safe and useful to show to non-technical users."""

    def __init__(self, message: str, detail: str = "", status: int = 400):
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.status = status


def new_id(prefix: str = "") -> str:
    return prefix + secrets.token_hex(6)


def check_id(value: str, what: str = "id") -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise UserError(f"Invalid {what}.", f"rejected {what}={value!r}")
    return value


def safe_join(base: Path, *parts: str) -> Path:
    """Join paths and guarantee the result stays inside ``base`` (path-traversal guard)."""
    base_r = base.resolve()
    p = base_r.joinpath(*parts).resolve()
    if p != base_r and base_r not in p.parents:
        raise UserError("Invalid file path.", f"path traversal attempt: {parts}")
    return p


_INVALID_FN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def sanitize_filename(name: str, max_len: int = 150, fallback: str = "certificate") -> str:
    name = unicodedata.normalize("NFC", name or "")
    name = _INVALID_FN.sub("_", name)
    name = re.sub(r"\s+", "_", name.strip())
    name = re.sub(r"_+", "_", name).strip("._ ")
    if not name:
        name = fallback
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name[:max_len].rstrip("._ ") or fallback


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("certstudio")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


log = setup_logging()


def hex_to_rgb(color: str | None, default=(0, 0, 0)):
    """'#rrggbb' -> (r,g,b) floats 0..1. Returns None for transparent/empty."""
    if color is None or color == "" or color == "transparent":
        return None
    c = color.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) == 8:
        c = c[:6]
    try:
        return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except Exception:
        return default


def int_to_hex(value: int) -> str:
    return "#%06x" % (value & 0xFFFFFF)


def rgb_floats_to_hex(rgb) -> str | None:
    if rgb is None:
        return None
    if len(rgb) == 1:
        rgb = (rgb[0], rgb[0], rgb[0])
    if len(rgb) == 4:  # CMYK
        c, m, y, k = rgb
        rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v * 255))) for v in rgb[:3])


import threading as _threading

# MuPDF is not thread-safe; serialise PDF work between request threads and export jobs.
PDF_LOCK = _threading.RLock()


def read_project_id(project_dir: Path) -> str:
    """Project id stored in the folder's marker file (folders are named after the project)."""
    try:
        v = (project_dir / ".csproject").read_text("utf-8").strip()
        if _ID_RE.match(v):
            return v
    except OSError:
        pass
    return project_dir.name
