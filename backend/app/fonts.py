"""Font registry: bundled, user-added, system and project (extracted from PDF) fonts.

Every font file gets a stable id. The browser editor loads the *same* font files through
``/api/fonts/file/{id}`` and uses the metrics returned by :func:`font_metrics`, so text layout
in the editor matches the PDF export exactly.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any

import pymupdf as fitz

from .config import BUNDLED_FONTS_DIR, FONT_INDEX_FILE, USER_FONTS_DIR
from .util import UserError, log

DEFAULT_FAMILY = "Open Sans"
FONT_EXTS = {".ttf", ".otf"}

_lock = threading.RLock()
_fonts: dict[str, dict[str, Any]] = {}          # id -> entry
_scanned = False

# Code points for which advance tables are sent to the browser.
_METRIC_RANGES = [(0x20, 0x7E), (0xA0, 0x24F), (0x2010, 0x2044), (0x20AC, 0x20AC), (0x2122, 0x2122)]


def _font_id(path: Path, source: str) -> str:
    return ("f" if source != "project" else "p") + hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:14]


def _read_names(path: Path) -> dict[str, Any] | None:
    """Return family/bold/italic using fontTools; None if unreadable."""
    try:
        from fontTools.ttLib import TTFont  # type: ignore
        tt = TTFont(str(path), lazy=True, fontNumber=0)
        name = tt["name"]

        def get(nid):
            rec = name.getName(nid, 3, 1, 0x409) or name.getName(nid, 1, 0, 0) or name.getName(nid, 3, 1)
            if rec is None:
                for r in name.names:
                    if r.nameID == nid:
                        rec = r
                        break
            return str(rec).strip() if rec is not None else ""

        family = get(1) or get(16) or path.stem
        sub = (get(2) or "Regular").lower()
        bold = "bold" in sub or "black" in sub or "heavy" in sub
        italic = "italic" in sub or "oblique" in sub
        if "OS/2" in tt:
            os2 = tt["OS/2"]
            fs = getattr(os2, "fsSelection", 0)
            if fs & 0x20:
                bold = True
            if fs & 0x01:
                italic = True
        tt.close()
        return {"family": family, "bold": bold, "italic": italic, "subfamily": sub}
    except Exception as exc:  # pragma: no cover - depends on system fonts
        log.debug("font name read failed %s: %s", path, exc)
        return None


def _system_font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if sys.platform.startswith("win"):
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
        la = os.environ.get("LOCALAPPDATA")
        if la:
            dirs.append(Path(la) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        dirs += [Path("/Library/Fonts"), Path("/System/Library/Fonts"), Path.home() / "Library" / "Fonts"]
    else:
        dirs += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts",
                 Path.home() / ".local" / "share" / "fonts"]
    return [d for d in dirs if d.exists()]


def _iter_font_files(root: Path, limit: int = 4000):
    n = 0
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if Path(f).suffix.lower() in FONT_EXTS:
                yield Path(dirpath) / f
                n += 1
                if n >= limit:
                    return


def _load_index() -> dict[str, Any]:
    try:
        return json.loads(FONT_INDEX_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _register_file(path: Path, source: str, index: dict[str, Any], family_override: str | None = None) -> dict | None:
    try:
        st = path.stat()
    except OSError:
        return None
    key = str(path)
    cached = index.get(key)
    if cached and cached.get("mtime") == st.st_mtime and cached.get("size") == st.st_size:
        info = cached
    else:
        names = _read_names(path)
        if not names:
            return None
        info = {**names, "mtime": st.st_mtime, "size": st.st_size}
        index[key] = info
    fid = _font_id(path, source)
    entry = {
        "id": fid,
        "family": family_override or info["family"],
        "bold": bool(info["bold"]),
        "italic": bool(info["italic"]),
        "path": str(path),
        "source": source,
    }
    _fonts[fid] = entry
    return entry


def scan(force: bool = False) -> None:
    global _scanned
    with _lock:
        if _scanned and not force:
            return
        index = _load_index()
        for p in sorted(BUNDLED_FONTS_DIR.glob("*")):
            if p.suffix.lower() in FONT_EXTS:
                _register_file(p, "bundled", index)
        for p in _iter_font_files(USER_FONTS_DIR):
            _register_file(p, "user", index)
        for d in _system_font_dirs():
            for p in _iter_font_files(d):
                _register_file(p, "system", index)
        try:
            FONT_INDEX_FILE.write_text(json.dumps(index), encoding="utf-8")
        except OSError:
            pass
        _scanned = True
        log.info("font scan complete: %d font files", len(_fonts))


def register_project_font(path: Path, family: str, key: str | None = None) -> dict | None:
    """Register a font extracted from a template PDF. Validates it loads in MuPDF.

    ``key`` (project id + file name) keeps the font id stable when the project folder is renamed or moved.
    """
    with _lock:
        try:
            fitz.Font(fontfile=str(path))
        except Exception:
            return None
        names = _read_names(path) or {"bold": False, "italic": False}
        fid = ("p" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:14]) if key else _font_id(path, "project")
        entry = {"id": fid, "family": family, "bold": bool(names.get("bold")), "italic": bool(names.get("italic")),
                 "path": str(path), "source": "project"}
        _fonts[fid] = entry
        return entry


def families(project_font_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """Group font files into families with regular/bold/italic/boldItalic variants."""
    scan()
    allowed_project = set(project_font_ids or [])
    fams: dict[str, dict[str, Any]] = {}
    order = {"project": 0, "bundled": 1, "user": 2, "system": 3}
    with _lock:
        for e in _fonts.values():
            if e["source"] == "project" and e["id"] not in allowed_project:
                continue
            f = fams.setdefault(e["family"], {"family": e["family"], "source": e["source"], "variants": {}})
            if order[e["source"]] < order[f["source"]]:
                f["source"] = e["source"]
            key = ("bold" if e["bold"] else "") + ("Italic" if e["italic"] else "")
            key = {"": "regular", "bold": "bold", "Italic": "italic", "boldItalic": "boldItalic"}[key]
            # prefer bundled/user over system duplicates
            prev = f["variants"].get(key)
            if prev is None or order[e["source"]] < order[_fonts[prev]["source"]]:
                f["variants"][key] = e["id"]
    out = [f for f in fams.values() if f["variants"]]
    for f in out:
        v = f["variants"]
        if "regular" not in v:
            v["regular"] = v.get("bold") or v.get("italic") or v.get("boldItalic")
    out.sort(key=lambda f: (order[f["source"]], f["family"].lower()))
    return out


def get_entry(font_id: str) -> dict[str, Any]:
    scan()
    e = _fonts.get(font_id)
    if not e:
        raise UserError("Font not found.", font_id, 404)
    return e


def _family_lookup(family: str) -> dict[str, str] | None:
    fam_l = (family or "").strip().lower()
    best: dict[str, str] = {}
    with _lock:
        for e in _fonts.values():
            if e["family"].lower() == fam_l:
                key = {(False, False): "regular", (True, False): "bold", (False, True): "italic",
                       (True, True): "boldItalic"}[(e["bold"], e["italic"])]
                if key not in best or e["source"] in ("bundled", "project"):
                    best[key] = e["id"]
    return best or None


def resolve(family: str, bold: bool = False, italic: bool = False) -> tuple[str, list[str]]:
    """Return (font_id, warnings) for the requested family/style with graceful fallback."""
    scan()
    warnings: list[str] = []
    variants = _family_lookup(family)
    if not variants:
        warnings.append(f'Font "{family}" is not installed; using {DEFAULT_FAMILY}.')
        variants = _family_lookup(DEFAULT_FAMILY) or {}
        if not variants:
            any_id = next(iter(_fonts))
            return any_id, warnings
    key = {(False, False): "regular", (True, False): "bold", (False, True): "italic", (True, True): "boldItalic"}[(bool(bold), bool(italic))]
    fid = variants.get(key)
    if not fid:
        alt = variants.get("bold" if bold else "italic" if italic else "regular") or variants.get("regular") or next(iter(variants.values()))
        if bold or italic:
            warnings.append(f'"{family}" has no {key} style; regular style used.')
        fid = alt
    return fid, warnings


@lru_cache(maxsize=256)
def get_font(font_id: str) -> fitz.Font:
    e = get_entry(font_id)
    return fitz.Font(fontfile=e["path"])


@lru_cache(maxsize=256)
def font_buffer(font_id: str) -> bytes:
    return Path(get_entry(font_id)["path"]).read_bytes()


@lru_cache(maxsize=256)
def font_metrics(font_id: str) -> dict[str, Any]:
    f = get_font(font_id)
    adv: dict[str, float] = {}
    for a, b in _METRIC_RANGES:
        for cp in range(a, b + 1):
            if f.has_glyph(cp):
                adv[str(cp)] = round(f.glyph_advance(cp), 5)
    return {"id": font_id, "ascender": f.ascender, "descender": f.descender, "advances": adv,
            "missingAdvance": round(f.glyph_advance(0x20) if f.has_glyph(0x20) else 0.5, 5)}


def missing_glyphs(font_id: str, text: str) -> list[str]:
    f = get_font(font_id)
    miss = []
    for ch in set(text):
        if ch in "\n\r\t ":
            continue
        if not f.has_glyph(ord(ch)):
            miss.append(ch)
    return sorted(miss)


# ----------------------------------------------------------------------------- user fonts
def add_user_font(filename: str, data: bytes) -> list[dict]:
    from .util import sanitize_filename
    ext = Path(filename).suffix.lower()
    if ext not in FONT_EXTS:
        raise UserError("Only .ttf and .otf font files are supported.")
    try:
        fitz.Font(fontbuffer=data)
    except Exception as exc:
        raise UserError("This font file could not be read.", str(exc))
    target = USER_FONTS_DIR / (sanitize_filename(Path(filename).stem) + ext)
    target.write_bytes(data)
    with _lock:
        idx = _load_index()
        e = _register_file(target, "user", idx)
    return [e] if e else []


_CSS_FACE = re.compile(r"@font-face\s*{(.*?)}", re.S)


def download_google_font(family: str) -> list[dict]:
    """Download TTF files of a Google Fonts family (needs internet). Returns registered entries."""
    family = (family or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9 ]{2,60}", family):
        raise UserError("Please enter a valid Google Fonts family name, e.g. 'Great Vibes'.")
    fam_q = urllib.parse.quote_plus(family)
    specs = [f"{fam_q}:ital,wght@0,400;0,700;1,400;1,700", f"{fam_q}:wght@400;700", fam_q]
    css = None
    last_err = ""
    for spec in specs:
        url = f"https://fonts.googleapis.com/css2?family={spec}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/4.0"})  # old UA => TTF urls
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                css = r.read().decode("utf-8", "replace")
                break
        except urllib.error.HTTPError as exc:
            last_err = f"HTTP {exc.code}"
            if exc.code == 400:
                continue
            break
        except Exception as exc:
            raise UserError("Could not reach Google Fonts. Check your internet connection, or install the font "
                            "on your computer and it will appear automatically.", str(exc))
    if not css:
        raise UserError(f'Google Fonts does not have a family called "{family}".', last_err)
    out_dir = USER_FONTS_DIR / "google"
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for block in _CSS_FACE.findall(css):
        m_url = re.search(r"url\((https://[^)]+)\)", block)
        if not m_url:
            continue
        style = re.search(r"font-style:\s*(\w+)", block)
        weight = re.search(r"font-weight:\s*(\d+)", block)
        italic = bool(style and style.group(1) == "italic")
        bold = bool(weight and int(weight.group(1)) >= 600)
        variant = ("Bold" if bold else "") + ("Italic" if italic else "") or "Regular"
        target = out_dir / f"{family.replace(' ', '')}-{variant}.ttf"
        try:
            req = urllib.request.Request(m_url.group(1), headers={"User-Agent": "Mozilla/4.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            fitz.Font(fontbuffer=data)
            target.write_bytes(data)
        except Exception as exc:
            log.warning("google font variant download failed: %s", exc)
            continue
        with _lock:
            e = _register_file(target, "user", _load_index(), family_override=family)
            if e:
                e["bold"], e["italic"] = bold, italic
                entries.append(e)
    if not entries:
        raise UserError(f'Could not download "{family}" from Google Fonts.')
    return entries


# ----------------------------------------------------------------------------- matching PDF fonts
_SUBSET = re.compile(r"^[A-Z]{6}\+")
_STYLE_WORDS = re.compile(r"[-,_ ]?(bold|semibold|demibold|black|heavy|extrabold|italic|oblique|regular|roman|book|medium|light|thin|mt|ps|psmt)\b", re.I)


def normalize_pdf_font_name(name: str) -> str:
    n = _SUBSET.sub("", name or "")
    n = n.split(",")[0]
    base = re.split(r"[-]", n)[0]
    base = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)       # PlayfairDisplay -> Playfair Display
    base = _STYLE_WORDS.sub("", base).strip()
    return base


_GENERIC_MAP = {
    "arial": ["Arial", "Liberation Sans", "Open Sans"],
    "helvetica": ["Arial", "Liberation Sans", "Open Sans"],
    "helv": ["Arial", "Liberation Sans", "Open Sans"],
    "times": ["Times New Roman", "Liberation Serif", "EB Garamond"],
    "times new roman": ["Times New Roman", "Liberation Serif", "EB Garamond"],
    "tiro": ["Times New Roman", "Liberation Serif", "EB Garamond"],
    "courier": ["Courier New", "Liberation Mono"],
    "cour": ["Courier New", "Liberation Mono"],
    "calibri": ["Calibri", "Carlito", "Open Sans"],
    "cambria": ["Cambria", "Caladea", "Lora"],
}


def match_family(pdf_font_name: str, serif: bool = False, mono: bool = False, script: bool = False) -> tuple[str, str]:
    """Map a PDF font name to an installed family. Returns (family, method)."""
    scan()
    base = normalize_pdf_font_name(pdf_font_name)
    cands = [base, base.replace(" ", ""), pdf_font_name]
    for c in _GENERIC_MAP.get(base.lower(), []):
        cands.append(c)
    with _lock:
        fams = {e["family"].lower(): e["family"] for e in _fonts.values() if e["source"] != "project"}
    for c in cands:
        if c and c.lower() in fams:
            return fams[c.lower()], "exact" if c == base else "alias"
    squashed = {k.replace(" ", ""): v for k, v in fams.items()}
    if base.replace(" ", "").lower() in squashed:
        return squashed[base.replace(" ", "").lower()], "exact"
    if script:
        return "Great Vibes", "fallback-script"
    if mono:
        return ("Courier New" if "courier new" in fams else "Liberation Mono" if "liberation mono" in fams else DEFAULT_FAMILY), "fallback-mono"
    if serif:
        return "EB Garamond", "fallback-serif"
    return DEFAULT_FAMILY, "fallback-sans"
