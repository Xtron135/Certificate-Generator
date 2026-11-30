"""Optional OCR using Tesseract (via pytesseract). Everything stays local."""
from __future__ import annotations

import os
import shutil
import sys
from functools import lru_cache
from typing import Any

from .config import load_settings

_WIN_CANDIDATES = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
]


def _tesseract_path() -> str | None:
    custom = (load_settings().get("ocr") or {}).get("tesseractPath") or ""
    if custom and os.path.exists(custom):
        return custom
    p = shutil.which("tesseract")
    if p:
        return p
    if sys.platform.startswith("win"):
        for c in _WIN_CANDIDATES:
            if os.path.exists(c):
                return c
    return None


def available() -> tuple[bool, str]:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False, "OCR is not available because the 'pytesseract' package is missing."
    path = _tesseract_path()
    if not path:
        return False, ("OCR (text recognition for scanned PDFs) needs Tesseract, which is not installed. "
                       "Install it from https://github.com/UB-Mannheim/tesseract/wiki (Windows) or "
                       "'sudo apt install tesseract-ocr' (Linux). You can still mark fields manually.")
    return True, path


@lru_cache(maxsize=1)
def languages() -> list[str]:
    ok, path = available()
    if not ok:
        return []
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = path
    try:
        return sorted(pytesseract.get_languages(config=""))
    except Exception:
        return ["eng"]


def ocr_lines(img, lang: str = "eng") -> list[dict[str, Any]]:
    """Return text lines: [{text, bbox(px), conf}] for a PIL image."""
    ok, path = available()
    if not ok:
        raise RuntimeError(path)
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = path
    langs = languages()
    want = [l for l in (lang or "eng").split("+") if l in langs] or (["eng"] if "eng" in langs else langs[:1])
    data = pytesseract.image_to_data(img, lang="+".join(want), output_type=pytesseract.Output.DICT, config="--psm 3")
    lines: dict[tuple, dict] = {}
    for i, word in enumerate(data["text"]):
        w = (word or "").strip()
        try:
            conf = float(data["conf"][i])
        except Exception:
            conf = -1
        if not w or conf < 30:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x, y, ww, hh = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        ln = lines.setdefault(key, {"words": [], "bbox": [x, y, x + ww, y + hh], "confs": []})
        ln["words"].append(w)
        ln["confs"].append(conf)
        b = ln["bbox"]
        ln["bbox"] = [min(b[0], x), min(b[1], y), max(b[2], x + ww), max(b[3], y + hh)]
    out = []
    for ln in lines.values():
        text = " ".join(ln["words"])
        if len(text) < 2 and not text.isalnum():
            continue
        conf = sum(ln["confs"]) / len(ln["confs"])
        if conf < 55 or (len(text) <= 4 and conf < 80):
            continue  # likely noise (signatures, ornaments)
        out.append({"text": text, "bbox": ln["bbox"], "conf": conf})
    out.sort(key=lambda l: (l["bbox"][1], l["bbox"][0]))
    return out
