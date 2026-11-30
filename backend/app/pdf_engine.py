"""PDF template handling: validation, page previews, page arrangement and element analysis.

Analysis produces an editable document model. Every detected element keeps an ``origin`` record
(stored in ``analysis.json``) that tells the background cleaner how to remove that element from
the original page once the user turns it into an editable object ("detaching").
"""
from __future__ import annotations

import io
import json
import math
import re
import statistics
from pathlib import Path
from typing import Any

import pymupdf as fitz

from . import fonts as fontreg
from .textlayout import Measurer
from .util import UserError, int_to_hex, log, new_id, rgb_floats_to_hex

fitz.TOOLS.mupdf_display_errors(False)

# ----------------------------------------------------------------------------- opening / validation


def open_pdf_bytes(data: bytes) -> fitz.Document:
    if not data[:1024].lstrip().startswith(b"%PDF") and b"%PDF" not in data[:1024]:
        raise UserError("This file is not a PDF. Please upload a certificate template in PDF format.")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise UserError("This PDF is damaged and could not be opened. Try re-exporting it from your design tool.", str(exc))
    if doc.needs_pass:
        if not doc.authenticate(""):
            raise UserError("This PDF is password-protected. Remove the password (e.g. print to PDF) and upload it again.")
    if doc.page_count == 0:
        raise UserError("This PDF has no pages.")
    return doc


def page_kind(page: fitz.Page) -> str:
    """native | scanned | mixed"""
    text = page.get_text("text").strip()
    area = abs(page.rect)
    big_image = False
    for info in page.get_image_info():
        r = fitz.Rect(info["bbox"]) & page.rect
        if abs(r) > 0.6 * area:
            big_image = True
            break
    if len(text) < 3 and big_image:
        return "scanned"
    if big_image:
        return "mixed"
    return "native"


def source_info(doc: fitz.Document) -> list[dict[str, Any]]:
    pages = []
    for p in doc:
        r = p.rect
        pages.append({"index": p.number, "width": round(r.width, 2), "height": round(r.height, 2),
                      "rotation": p.rotation, "kind": page_kind(p),
                      "orientation": "landscape" if r.width > r.height else "portrait"})
    return pages


def render_page_png(doc: fitz.Document, index: int, zoom: float = 1.0, rotate: int = 0, max_px: int = 4000) -> bytes:
    page = doc[index]
    z = max(0.05, min(zoom, max_px / max(page.rect.width, page.rect.height)))
    mat = fitz.Matrix(z, z).prerotate(rotate)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    return pix.tobytes("png")


def build_template(src: fitz.Document, arrangement: list[dict[str, Any]]) -> fitz.Document:
    """Create the working template document from user page choices.

    arrangement: [{"source": int, "rotation": 0|90|180|270}] or {"blank": True, "width":, "height":}
    Rotation (including any /Rotate already in the source) is baked into the content so that all
    later coordinates are plain unrotated page coordinates.
    """
    out = fitz.open()
    for item in arrangement:
        if item.get("blank"):
            out.new_page(width=float(item.get("width", 842)), height=float(item.get("height", 595)))
            continue
        si = int(item["source"])
        if si < 0 or si >= src.page_count:
            raise UserError("Invalid page selection.")
        rot = (int(item.get("rotation", 0)) + src[si].rotation) % 360
        if rot == 0:
            out.insert_pdf(src, from_page=si, to_page=si)
            out[-1].set_rotation(0)
        else:
            tmp = fitz.open()
            tmp.insert_pdf(src, from_page=si, to_page=si)
            tmp[0].set_rotation(0)
            w, h = tmp[0].rect.width, tmp[0].rect.height
            if rot in (90, 270):
                w, h = h, w
            np_ = out.new_page(width=w, height=h)
            # show_pdf_page rotates counter-clockwise for positive values; /Rotate is clockwise.
            np_.show_pdf_page(np_.rect, tmp, 0, rotate=-rot)
    return out


# ----------------------------------------------------------------------------- helpers
ANCHOR_RE = re.compile(r"(awarded\s+to|presented\s+to|certif(y|ies)\s+that|conferred\s+(up)?on|granted\s+to|"
                       r"this\s+is\s+to\s+certify|is\s+hereby\s+(awarded|presented|given)\s*(to)?|given\s+to|recogni[sz]es?|"
                       r"diberikan\s+kepada|dianugerahkan\s+kepada|disampaikan\s+kepada|adalah\s+(dengan\s+ini\s+)?disahkan\s+bahawa|"
                       r"proudly\s+presented\s+to|in\s+recognition\s+of|congratulat\w*)\s*[:,-]?\s*$", re.I)
COMPLETED_RE = re.compile(r"(complet|particip|attend|for\s+(successfully|his|her|their|outstanding)|telah\s+(menyertai|menghadiri|tamat)|"
                          r"has\s+(successfully|been)|for\s+the|in\s+the)", re.I)
PLACEHOLDER_RES = [
    re.compile(r"\{\{\s*([A-Za-z][A-Za-z0-9_ ]{0,30}?)\s*\}\}"),
    re.compile(r"\{\s*([A-Za-z][A-Za-z0-9_ ]{0,30}?)\s*\}"),
    re.compile(r"<<\s*([A-Za-z][A-Za-z0-9_ ]{0,30}?)\s*>>"),
    re.compile(r"«\s*([A-Za-z][A-Za-z0-9_ ]{0,30}?)\s*»"),
    re.compile(r"\[\s*([A-Z][A-Z0-9_ ]{1,30}?)\s*\]"),
    re.compile(r"%([A-Z][A-Z0-9_]{1,30})%"),
]
NAME_SAMPLE_RE = re.compile(r"^\s*(participant'?s?\s+name|name\s+here|your\s+name(\s+here)?|recipient'?s?\s+name|full\s+name|"
                            r"nama\s+peserta|nama\s+penuh|name\s+surname|first\s+name\s+last\s+name|john\s+doe|jane\s+doe|"
                            r"nama\s+anda|student\s+name|attendee\s+name)\s*$", re.I)
ID_VALUE_RE = re.compile(r"(\d{6}\s*-\s*\d{2}\s*-\s*\d{4}|\b\d{12}\b|[Xx0#]{6}\s*-\s*[Xx0#]{2}\s*-\s*[Xx0#]{4}|[Xx#]{12})")
ID_LABEL_RE = re.compile(r"\b(ic\s*(no\.?|number)?|no\.?\s*k\s*/?\s*p|nric|my\s?kad|id\s*(no\.?|number)|identification\s*(no\.?|number)?|passport(\s*no\.?)?)\s*[:.]?\s*", re.I)
_CN_QUAL = r"(?:registration|record|reference|ref|serial|verification|validation|reg|issue|issuance|unique|tracking|control|award|document|doc)"
_CN_KEY = r"(?:id|i\.d\.|no|nos|number|num|nbr|#|code|ref|reference)"
_CN_WORD = r"(?:certificates?|certs?|credential|cert)"
CERTNO_LABEL_RE = re.compile(
    rf"(?:\b{_CN_WORD}\.?\s*(?:{_CN_QUAL}\.?\s*)*{_CN_KEY}(?![A-Za-z])\.?(?:\s*(?:no|number)(?![A-Za-z])\.?)?"
    rf"|\b{_CN_QUAL}\.?\s*{_CN_KEY}(?![A-Za-z])\.?"
    r"|\b(?:no|nombor|nom|bil)\.?\s*(?:sijil|siri|rujukan|pendaftaran|daftar)\b)"
    r"\s*[:.#\-–]?\s*", re.I)
CERTNO_VALUE_RE = re.compile(r"^(?=.*[0-9Xx#])[A-Za-z0-9][A-Za-z0-9\-/#._]{1,40}(?:\s[A-Za-z0-9\-/#._]{1,20}){0,2}$")
BLANK_VALUE_RE = re.compile(r"^[_.\-–\s]*$")
DATE_RE = re.compile(r"(\b\d{1,2}(st|nd|rd|th)?\s*(-|–|to|&|and)?\s*(\d{1,2}(st|nd|rd|th)?\s+)?(jan|feb|mac|mar|apr|may|mei|jun|jul|ogos|aug|sep|oct|okt|nov|dec|dis)[a-z]*\.?,?\s+\d{4}\b|"
                     r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(st|nd|rd|th)?,?\s+\d{4}\b|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b)", re.I)
TITLE_RE = re.compile(r"(certificate|sijil|award|diploma|achievement|appreciation|penghargaan|completion|participation|recognition|attendance)", re.I)
ORG_RE = re.compile(r"(sdn\.?\s*bhd|berhad|\bbhd\b|universit|institut|academy|akademi|college|kolej|ltd|inc\.|corporation|foundation|"
                    r"association|persatuan|kementerian|ministry|jabatan|department|school|sekolah|club|kelab|organi[sz]ed\s+by|anjuran)", re.I)
SIGN_RE = re.compile(r"(director|manager|ceo|chairman|president|principal|pengarah|pengurus|dean|head\s+of|trainer|instructor|"
                     r"facilitator|coordinator|penyelaras|signature|tandatangan|founder|lecturer|pensyarah|secretary|setiausaha|"
                     r"organi[sz]er|speaker|\bdr\.|\bprof\.|\bdato|\btan\s+sri|\bdatuk)", re.I)
VENUE_RE = re.compile(r"(\bheld\s+at\b|\bvenue\b|\bbertempat\b|\blocation\b|\bdewan\b|\bhall\b|\bhotel\b|\bonline\b|\bvirtual\b)", re.I)
TRAINER_RE = re.compile(r"(trainer|facilitator|speaker|instructor|conducted\s+by|penceramah|jurulatih)", re.I)
SCRIPT_FONT_RE = re.compile(r"(script|vibes|brush|hand|signature|pacifico|allura|calligra|parisienne|pinyon|sacramento|tangerine|"
                            r"satisfy|cookie|kaushan|lobster|amatic|caveat|dancing|alex|monotype\s*corsiva|edwardian|vivaldi)", re.I)

STD_PLACEHOLDERS = {
    "NAME": "NAME", "PARTICIPANT NAME": "NAME", "PARTICIPANT_NAME": "NAME", "FULL NAME": "NAME", "FULL_NAME": "NAME",
    "NAMA": "NAME", "NAMA PESERTA": "NAME", "RECIPIENT": "NAME", "RECIPIENT NAME": "NAME", "STUDENT NAME": "NAME",
    "ID": "ID_NUMBER", "ID NUMBER": "ID_NUMBER", "ID_NUMBER": "ID_NUMBER", "IC": "ID_NUMBER", "IC NUMBER": "ID_NUMBER",
    "IC_NUMBER": "ID_NUMBER", "IC NO": "ID_NUMBER", "NRIC": "ID_NUMBER", "MYKAD": "ID_NUMBER", "NO KP": "ID_NUMBER",
    "COURSE": "COURSE_NAME", "COURSE NAME": "COURSE_NAME", "COURSE_NAME": "COURSE_NAME", "WORKSHOP": "COURSE_NAME",
    "PROGRAM": "COURSE_NAME", "PROGRAMME": "COURSE_NAME", "EVENT": "COURSE_NAME", "DATE": "DATE", "TARIKH": "DATE",
    "VENUE": "VENUE", "LOCATION": "VENUE", "TRAINER": "TRAINER", "SPEAKER": "TRAINER",
    "CERTIFICATE NUMBER": "CERTIFICATE_NUMBER", "CERTIFICATE_NUMBER": "CERTIFICATE_NUMBER", "CERT NO": "CERTIFICATE_NUMBER",
    "CERT_NO": "CERTIFICATE_NUMBER", "SERIAL": "CERTIFICATE_NUMBER",
}

ROLE_LABELS = {
    "title": "Certificate Title", "subtitle": "Subtitle", "name": "Participant Name", "id": "ID Number",
    "course": "Course / Workshop Name", "date": "Date", "venue": "Venue", "trainer": "Trainer", "organization": "Organization",
    "certno": "Certificate Number", "signature": "Signature", "signature_text": "Signature Text", "footer": "Footer Text",
    "logo": "Logo", "background": "Background", "border": "Border", "line": "Line", "qr": "QR Code", "image": "Image",
    "decoration": "Decorative Shape", "section": "Coloured Section", "watermark": "Watermark", "text": "Text",
    "label": "Label Text", "custom": "Field",
}


def _std_key(raw: str) -> str:
    k = re.sub(r"[_\s]+", " ", raw.strip().upper())
    return STD_PLACEHOLDERS.get(k, STD_PLACEHOLDERS.get(k.replace(" ", "_"), re.sub(r"\s+", "_", k)))


def _measurer_for(font_id: str) -> Measurer:
    f = fontreg.get_font(font_id)
    return Measurer(fontreg.font_metrics(font_id), fallback=lambda ch: f.glyph_advance(ord(ch)))


def _box_from_baseline(baseline: float, size: float, lh: float, m: Measurer, nlines: int = 1) -> tuple[float, float]:
    """Return (top_y, height) for a text box whose first baseline should be at ``baseline``."""
    line_h = size * lh
    glyph_h = (m.ascender - m.descender) * size
    off = (line_h - glyph_h) / 2 + m.ascender * size
    return baseline - off, line_h * nlines


class _Ctx:
    def __init__(self, doc: fitz.Document, project_dir: Path, page: fitz.Page):
        self.doc = doc
        self.dir = project_dir
        self.page = page
        self.W = page.rect.width
        self.H = page.rect.height
        self.origins: dict[str, Any] = {}
        self.elements: list[dict[str, Any]] = []
        self.globals: dict[str, str] = {}
        self.warnings: list[str] = []
        self.cert_hint: dict[str, Any] | None = None


# ----------------------------------------------------------------------------- embedded fonts
def extract_embedded_fonts(doc: fitz.Document, project_dir: Path) -> dict[str, dict[str, Any]]:
    """Save TrueType/OpenType fonts embedded in the PDF and register them as project fonts.

    Returns {pdf_basefont_name: {"family":..., "fontId":...}}
    """
    out: dict[str, dict[str, Any]] = {}
    fdir = project_dir / "fonts"
    fdir.mkdir(exist_ok=True)
    seen = set()
    for page in doc:
        try:
            flist = page.get_fonts(full=True)
        except Exception:
            continue
        for f in flist:
            xref, ext, _typ, basefont = f[0], f[1], f[2], f[3]
            if xref in seen:
                continue
            seen.add(xref)
            if ext not in ("ttf", "otf"):
                continue
            try:
                _name, ext2, _t, buf = doc.extract_font(xref)
            except Exception:
                continue
            if not buf:
                continue
            fam_base = fontreg.normalize_pdf_font_name(basefont) or f"Font{xref}"
            style = re.sub(r"^[A-Z]{6}\+", "", basefont)
            family = f"{style} (from PDF)"
            path = fdir / f"emb_{xref}.{ext2 or ext}"
            path.write_bytes(buf)
            from .util import read_project_id
            entry = fontreg.register_project_font(path, family, key=f"{read_project_id(project_dir)}/{path.name}")
            if entry:
                out[basefont] = {"family": family, "fontId": entry["id"], "base": fam_base, "file": path.name}
    return out


# ----------------------------------------------------------------------------- text extraction
def _span_style(span: dict) -> tuple:
    return (span["font"], round(span["size"] * 2) / 2, span["color"], span["flags"] & (16 | 2))


def _choose_family(span_font: str, flags: int, text: str, embedded: dict[str, dict]) -> tuple[str, bool, bool, str, str | None]:
    """Return (family, bold, italic, method, embedded_font_id)."""
    name_l = span_font.lower()
    bold = bool(flags & 16) or bool(re.search(r"bold|black|heavy|semibold|demi", name_l))
    italic = bool(flags & 2) or bool(re.search(r"italic|oblique", name_l))
    serif = bool(flags & 4)
    mono = bool(flags & 8)
    script = bool(SCRIPT_FONT_RE.search(span_font))
    family, method = fontreg.match_family(span_font, serif=serif, mono=mono, script=script)
    emb = embedded.get(span_font)
    if method.startswith("fallback") and emb:
        try:
            f = fontreg.get_font(emb["fontId"])
            if all(f.has_glyph(ord(c)) for c in text if not c.isspace()):
                return emb["family"], False, False, "embedded", emb["fontId"]
        except Exception:
            pass
    if script:
        bold = italic = False
    return family, bold, italic, method, None


def _extract_text(ctx: _Ctx, embedded: dict[str, dict]) -> None:
    page = ctx.page
    try:
        d = page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    except Exception as exc:
        ctx.warnings.append("Some text could not be read from this page.")
        log.warning("get_text failed: %s", exc)
        return
    runs: list[dict[str, Any]] = []
    for b_i, block in enumerate(d.get("blocks", [])):
        if block.get("type") != 0:
            continue
        for l_i, line in enumerate(block.get("lines", [])):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip() != "" or len(line.get("spans", [])) > 1]
            if not spans:
                continue
            groups: list[list[dict]] = []
            for s in spans:
                if groups and _span_style(groups[-1][-1]) == _span_style(s):
                    groups[-1].append(s)
                elif groups and not s["text"].strip():
                    groups[-1].append(s)
                else:
                    groups.append([s])
            for g in groups:
                text = "".join(s["text"] for s in g)
                if not text.strip():
                    continue
                lead = len(text) - len(text.lstrip())
                text_stripped = text.strip()
                bbox = fitz.Rect(g[0]["bbox"])
                for s in g[1:]:
                    bbox |= fitz.Rect(s["bbox"])
                first = next(s for s in g if s["text"].strip())
                origin = first["origin"]
                runs.append({
                    "text": text_stripped, "bbox": bbox, "origin": origin, "font": first["font"],
                    "size": first["size"], "color": first["color"], "flags": first["flags"],
                    "alpha": first.get("alpha", 255), "dir": line.get("dir", (1, 0)), "block": b_i, "line": l_i,
                    "lead": lead, "spanRects": [fitz.Rect(s["bbox"]) for s in g],
                })
    # Words placed individually on the same baseline (typical for justified text from design tools)
    # come out as separate "lines" — join them back into one visual line.
    joined: list[dict] = []
    for r in runs:
        if joined:
            pv = joined[-1]
            gap = r["bbox"].x0 - pv["bbox"].x1
            if (pv["block"] == r["block"] and abs(pv["origin"][1] - r["origin"][1]) < 0.3 * r["size"]
                    and pv["font"] == r["font"] and abs(pv["size"] - r["size"]) < 0.6 and pv["color"] == r["color"]
                    and -0.5 * r["size"] < gap < 3 * r["size"] and abs(r["dir"][1]) < 0.01):
                sep = " " if gap > 0.12 * r["size"] and not pv["text"].endswith(" ") else ""
                pv["text"] = pv["text"] + sep + r["text"]
                pv["bbox"] = pv["bbox"] | r["bbox"]
                pv["spanRects"] += r["spanRects"]
                continue
        joined.append(dict(r))
    line_no: dict[int, int] = {}
    for r in joined:
        line_no[r["block"]] = line_no.get(r["block"], -1) + 1
        r["line"] = line_no[r["block"]]
    runs = joined

    # merge consecutive lines of the same block & style into paragraphs
    merged: list[list[dict]] = []
    for r in runs:
        if merged:
            prev = merged[-1][-1]
            same_style = (prev["font"] == r["font"] and abs(prev["size"] - r["size"]) < 0.6 and prev["color"] == r["color"])
            gap = r["origin"][1] - prev["origin"][1]
            horiz = abs(r["dir"][1]) < 0.01 and abs(prev["dir"][1]) < 0.01
            overlap_x = min(prev["bbox"].x1, r["bbox"].x1) - max(prev["bbox"].x0, r["bbox"].x0)
            if (same_style and horiz and r["block"] == prev["block"] and r["line"] == prev["line"] + 1
                    and 0.8 * r["size"] < gap < 1.9 * r["size"] and overlap_x > 0.3 * min(prev["bbox"].width, r["bbox"].width)):
                merged[-1].append(r)
                continue
        merged.append([r])

    for group in merged:
        _make_text_element(ctx, group, embedded)


def _make_text_element(ctx: _Ctx, group: list[dict], embedded: dict[str, dict]) -> None:
    r0 = group[0]
    text = "\n".join(r["text"] for r in group)
    family, bold, italic, method, _emb = _choose_family(r0["font"], r0["flags"], text, embedded)
    fid, _w = fontreg.resolve(family, bold, italic)
    m = _measurer_for(fid)
    size = round(r0["size"], 2)
    bbox = fitz.Rect(group[0]["bbox"])
    for r in group[1:]:
        bbox |= r["bbox"]
    n = len(group)
    if n > 1:
        deltas = [group[i + 1]["origin"][1] - group[i]["origin"][1] for i in range(n - 1)]
        lh = max(0.8, min(3.0, statistics.mean(deltas) / size))
    else:
        lh = 1.2
    # alignment
    page_cx = ctx.W / 2
    if n > 1:
        lefts = [r["bbox"].x0 for r in group]
        rights = [r["bbox"].x1 for r in group]
        centers = [(r["bbox"].x0 + r["bbox"].x1) / 2 for r in group]
        body_rights = rights[:-1]
        if (max(lefts) - min(lefts) < 2 and max(body_rights) - min(body_rights) < 2
                and (rights[-1] < max(body_rights) - 4 or max(rights) - min(rights) < 2) and len(group) >= 2
                and any(" " in r["text"] for r in group[:-1])):
            align = "justify"
        elif max(lefts) - min(lefts) < 2 and max(rights) - min(rights) > 4:
            align = "left"
        elif max(centers) - min(centers) < 3:
            align = "center"
        elif max(rights) - min(rights) < 2:
            align = "right"
        else:
            align = "left"
    else:
        cx = (bbox.x0 + bbox.x1) / 2
        align = "center" if abs(cx - page_cx) < 0.025 * ctx.W else "left"
        if align == "left" and bbox.x1 > ctx.W * 0.6 and bbox.x0 > ctx.W * 0.5 and abs(bbox.x1 - (ctx.W - bbox.x0 + bbox.width)) > 1:
            align = "left"
    widths = [m.width(r["text"], size) for r in group]
    ls = 0.0
    if n == 1 and len(r0["text"]) > 3:
        orig_w = r0["bbox"].width
        diff = (orig_w - widths[0]) / (len(r0["text"]) - 1)
        if abs(diff) > 0.35 and -2 < diff < 40 and method in ("exact", "alias", "embedded"):
            ls = round(diff, 2)
            widths = [m.width(r0["text"], size, ls)]
    content_w = max(widths)
    box_w = max(bbox.width, content_w) + 2
    angle = math.degrees(math.atan2(r0["dir"][1], r0["dir"][0]))
    rotation = round(angle, 2) if abs(angle) > 0.5 else 0.0
    top, height = _box_from_baseline(r0["origin"][1], size, lh, m, n)
    if rotation == 0:
        if align == "center":
            cx = (bbox.x0 + bbox.x1) / 2
            x = cx - box_w / 2
        elif align == "right":
            x = bbox.x1 - box_w + 1
        else:
            x = r0["origin"][0] - 1
        y = top
    else:
        off = r0["origin"][1] - top
        a = math.radians(rotation)
        ox, oy = r0["origin"]
        x = ox + off * math.sin(a)
        y = oy - off * math.cos(a)
        box_w = content_w + 2
        align = "left"
    # Re-flow paragraphs: lines that were wrapped automatically become spaces, real line breaks stay.
    # The text then re-wraps inside the same box when it is edited or a {FIELD} makes it longer.
    if n > 1 and rotation == 0:
        parts = [group[0]["text"]]
        for i in range(1, n):
            prev_t, nxt = group[i - 1]["text"], group[i]["text"]
            first_word = nxt.split(" ")[0]
            soft = m.width(prev_t + " " + first_word, size, ls) > box_w + 0.01 and not prev_t.endswith(":")
            if soft and nxt[:1] in "•-–*●▪◦" :
                soft = False
            parts.append((" " if soft else "\n") + nxt)
        text = "".join(parts)
    key = new_id("o")
    ctx.origins[key] = {"kind": "text", "rects": [list(rr) for r in group for rr in r["spanRects"]]}
    el = {
        "id": new_id("e"), "type": "text", "name": "", "role": "text",
        "x": round(x, 2), "y": round(y, 2), "width": round(box_w, 2), "height": round(height, 2),
        "rotation": rotation, "opacity": round(r0["alpha"] / 255, 3), "locked": False, "visible": True,
        "text": text, "fontFamily": family, "bold": bold, "italic": italic, "underline": False,
        "fontSize": size, "color": int_to_hex(r0["color"]), "align": align, "vAlign": "top",
        "lineHeight": round(lh, 3), "letterSpacing": ls, "wrap": rotation == 0, "autoFit": False, "minFontSize": 6,
        "bgColor": None, "strokeColor": None, "strokeWidth": 0, "shadow": None,
        "detached": False,
        "origin": {"key": key, "kind": "text", "method": "native", "bbox": [round(v, 2) for v in bbox],
                   "pdfFont": r0["font"], "fontMatch": method, "confidence": 0.95},
    }
    ctx.elements.append(el)


# ----------------------------------------------------------------------------- images
def _save_asset(project_dir: Path, data: bytes, ext: str) -> str:
    aid = new_id("a")
    (project_dir / "assets").mkdir(exist_ok=True)
    (project_dir / "assets" / f"{aid}.{ext}").write_bytes(data)
    return aid


def _extract_image_bytes(doc: fitz.Document, xref: int) -> tuple[bytes, str]:
    info = doc.extract_image(xref)
    smask = info.get("smask", 0) if info else 0
    if info and not smask and info.get("ext") in ("jpeg", "jpg", "png") and info.get("colorspace", 3) in (1, 3):
        return info["image"], "jpg" if info["ext"] in ("jpeg", "jpg") else "png"
    pix = fitz.Pixmap(doc, xref)
    if smask:
        try:
            mask = fitz.Pixmap(doc, smask)
            if pix.alpha:
                pix = fitz.Pixmap(pix, 0)
            if pix.colorspace and pix.colorspace.n > 3:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            pix = fitz.Pixmap(pix, mask)
        except Exception:
            pass
    if pix.colorspace and pix.colorspace.n > 3:
        pix = fitz.Pixmap(fitz.csRGB, pix)
    return pix.tobytes("png"), "png"


def _image_stats(data: bytes) -> dict[str, float]:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("L")
        im.thumbnail((128, 128))
        hist = im.histogram()
        total = sum(hist) or 1
        dark = sum(hist[:60]) / total
        light = sum(hist[200:]) / total
        return {"bw": dark + light, "dark": dark, "light": light}
    except Exception:
        return {"bw": 0, "dark": 0, "light": 0}


def _extract_images(ctx: _Ctx) -> None:
    page, doc = ctx.page, ctx.doc
    try:
        infos = page.get_image_info(xrefs=True)
    except Exception:
        infos = []
    xref_count: dict[int, int] = {}
    for info in infos:
        xref_count[info.get("xref", 0)] = xref_count.get(info.get("xref", 0), 0) + 1
    for info in infos:
        xref = info.get("xref", 0)
        bbox = fitz.Rect(info["bbox"]) & ctx.page.rect
        if bbox.is_empty or bbox.width < 2 or bbox.height < 2:
            continue
        try:
            if xref:
                data, ext = _extract_image_bytes(doc, xref)
            else:
                clip = fitz.Rect(info["bbox"])
                pix = page.get_pixmap(clip=clip, dpi=200, alpha=False)
                data, ext = pix.tobytes("png"), "png"
        except Exception as exc:
            ctx.warnings.append("An image could not be extracted and stays part of the background.")
            log.warning("image extraction failed xref=%s: %s", xref, exc)
            continue
        aid = _save_asset(ctx.dir, data, ext)
        a, b, c, d, e, f = info["transform"]
        wx, wy = math.hypot(a, b), math.hypot(c, d)
        det = a * d - b * c
        flip_y = det < 0
        rot = math.degrees(math.atan2(b, a))
        if flip_y:
            ox, oy = e + c, f + d
        else:
            ox, oy = e, f
        if abs(rot) < 0.01:
            rot = 0.0
        key = new_id("o")
        ctx.origins[key] = {"kind": "image", "xref": xref, "bbox": list(bbox), "sharedXref": xref_count.get(xref, 1) > 1}
        stats = _image_stats(data)
        el = {
            "id": new_id("e"), "type": "image", "name": "", "role": "image",
            "x": round(ox, 2), "y": round(oy, 2), "width": round(wx, 2), "height": round(wy, 2),
            "rotation": round(rot, 2), "opacity": 1, "locked": False, "visible": True,
            "assetId": aid, "keepRatio": True, "flipX": False, "flipY": flip_y, "crop": None,
            "detached": False,
            "origin": {"key": key, "kind": "image", "method": "native", "bbox": [round(v, 2) for v in bbox],
                       "xref": xref, "confidence": 0.9, "bw": round(stats["bw"], 3),
                       "detachable": bool(xref)},
        }
        ctx.elements.append(el)


# ----------------------------------------------------------------------------- vector drawings
def _fmt(v: float) -> str:
    return ("%.2f" % v).rstrip("0").rstrip(".")


def _path_to_svg(path: dict, ox: float, oy: float) -> str:
    out: list[str] = []
    cur = None
    for it in path.get("items", []):
        op = it[0]
        if op == "l":
            p1, p2 = it[1], it[2]
            if cur is None or abs(cur.x - p1.x) > 0.01 or abs(cur.y - p1.y) > 0.01:
                out.append(f"M{_fmt(p1.x - ox)} {_fmt(p1.y - oy)}")
            out.append(f"L{_fmt(p2.x - ox)} {_fmt(p2.y - oy)}")
            cur = p2
        elif op == "c":
            p1, c1, c2, p2 = it[1], it[2], it[3], it[4]
            if cur is None or abs(cur.x - p1.x) > 0.01 or abs(cur.y - p1.y) > 0.01:
                out.append(f"M{_fmt(p1.x - ox)} {_fmt(p1.y - oy)}")
            out.append(f"C{_fmt(c1.x - ox)} {_fmt(c1.y - oy)} {_fmt(c2.x - ox)} {_fmt(c2.y - oy)} {_fmt(p2.x - ox)} {_fmt(p2.y - oy)}")
            cur = p2
        elif op == "re":
            r = it[1]
            out.append(f"M{_fmt(r.x0 - ox)} {_fmt(r.y0 - oy)}L{_fmt(r.x1 - ox)} {_fmt(r.y0 - oy)}L{_fmt(r.x1 - ox)} {_fmt(r.y1 - oy)}L{_fmt(r.x0 - ox)} {_fmt(r.y1 - oy)}Z")
            cur = None
        elif op == "qu":
            q = it[1]
            out.append(f"M{_fmt(q.ul.x - ox)} {_fmt(q.ul.y - oy)}L{_fmt(q.ur.x - ox)} {_fmt(q.ur.y - oy)}L{_fmt(q.lr.x - ox)} {_fmt(q.lr.y - oy)}L{_fmt(q.ll.x - ox)} {_fmt(q.ll.y - oy)}Z")
            cur = None
    if path.get("closePath") and out and not out[-1].endswith("Z"):
        out.append("Z")
    return "".join(out)


def _vector_element(ctx: _Ctx, paths: list[dict], rect: fitz.Rect, role: str) -> dict[str, Any]:
    ox, oy = rect.x0, rect.y0
    too_complex = sum(len(p.get("items", [])) for p in paths) > 4000
    vpaths = []
    if not too_complex:
        for p in paths:
            fill = rgb_floats_to_hex(p.get("fill")) if p.get("fill") is not None else None
            stroke = rgb_floats_to_hex(p.get("color")) if p.get("color") is not None and p.get("type") in ("s", "fs") else None
            if p.get("type") == "f":
                stroke = None
            d = _path_to_svg(p, ox, oy)
            if not d:
                continue
            lc = p.get("lineCap")
            vpaths.append({
                "d": d, "fill": fill, "stroke": stroke, "strokeWidth": round(p.get("width") or 0, 3) if stroke else 0,
                "evenOdd": bool(p.get("even_odd")), "fillOpacity": p.get("fill_opacity") if p.get("fill_opacity") is not None else 1,
                "strokeOpacity": p.get("stroke_opacity") if p.get("stroke_opacity") is not None else 1,
                "lineCap": int(lc[0]) if isinstance(lc, (tuple, list)) and lc else int(lc or 0),
                "lineJoin": int(p.get("lineJoin") or 0),
            })
    key = new_id("o")
    pad = 1.5
    ctx.origins[key] = {"kind": "vector", "bbox": [rect.x0 - pad, rect.y0 - pad, rect.x1 + pad, rect.y1 + pad]}
    w = max(rect.width, 0.5)
    h = max(rect.height, 0.5)
    return {
        "id": new_id("e"), "type": "vector", "name": "", "role": role,
        "x": round(ox, 2), "y": round(oy, 2), "width": round(w, 2), "height": round(h, 2), "rotation": 0,
        "opacity": 1, "locked": False, "visible": True, "paths": vpaths, "natWidth": round(w, 2), "natHeight": round(h, 2),
        "keepRatio": False, "detached": False,
        "origin": {"key": key, "kind": "vector", "method": "vector", "bbox": [round(v, 2) for v in rect], "confidence": 0.8,
                   "pathCount": len(paths), "detachable": not too_complex},
    }


def _extract_vectors(ctx: _Ctx) -> None:
    page = ctx.page
    try:
        drawings = page.get_drawings()
    except Exception as exc:
        log.warning("get_drawings failed: %s", exc)
        return
    if not drawings:
        return
    area = ctx.W * ctx.H
    big: list[dict] = []
    rest: list[dict] = []
    for p in drawings:
        r = fitz.Rect(p["rect"])
        if r.width * r.height > 0.5 * area or (r.width > 0.85 * ctx.W and r.height > 0.85 * ctx.H):
            big.append(p)
        else:
            rest.append(p)
    for p in big:
        r = fitz.Rect(p["rect"])
        fill = p.get("fill")
        is_white = fill is not None and all(v > 0.985 for v in (fill if len(fill) != 4 else [1 - fill[3]] * 3))
        if p.get("type") == "f" and is_white:
            continue  # white paper fill — nothing to edit
        role = "background" if p.get("type") in ("f",) else "border"
        if p.get("type") == "fs" and fill is not None and r.width * r.height > 0.9 * area:
            role = "background"
        ctx.elements.append(_vector_element(ctx, [p], r, role))
    if not rest:
        return
    try:
        clusters = page.cluster_drawings(drawings=rest, x_tolerance=3, y_tolerance=3)
    except Exception:
        clusters = [fitz.Rect(p["rect"]) for p in rest]
    buckets: list[list[dict]] = [[] for _ in clusters]
    for p in rest:
        r = fitz.Rect(p["rect"])
        best = None
        for i, c in enumerate(clusters):
            if fitz.Rect(c).contains(r) or (fitz.Rect(c) + (-1, -1, 1, 1)).contains(r):
                best = i
                break
        if best is None:
            clusters.append(r)
            buckets.append([p])
        else:
            buckets[best].append(p)
    for c, paths in zip(clusters, buckets):
        if not paths:
            continue
        rect = fitz.Rect(paths[0]["rect"])
        for p in paths[1:]:
            rect |= fitz.Rect(p["rect"])
        if rect.width < 0.5 and rect.height < 0.5:
            continue
        if rect.height <= 3 and rect.width > 25:
            role = "line"
        elif rect.width <= 3 and rect.height > 25:
            role = "line"
        elif rect.width * rect.height > 0.04 * area and any(p.get("fill") is not None for p in paths):
            role = "section"
        else:
            role = "decoration"
        ctx.elements.append(_vector_element(ctx, paths, rect, role))


# ----------------------------------------------------------------------------- raster pages (scanned)
def _pixels(img) -> list:
    f = getattr(img, "get_flattened_data", None)
    return list(f()) if f else list(img.getdata())


def _render_page_image(page: fitz.Page, dpi: int = 200):
    from PIL import Image
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples), dpi / 72.0


def _sample_cover_color(img, rect_px) -> str:
    """Median colour of a ring just outside ``rect_px`` (x0,y0,x1,y1) — used to hide raster content."""
    x0, y0, x1, y1 = [int(v) for v in rect_px]
    W, H = img.size
    pad = 4
    pts = []
    for x in range(max(0, x0 - pad), min(W, x1 + pad), max(1, (x1 - x0) // 40 or 1)):
        for y in (max(0, y0 - pad), min(H - 1, y1 + pad)):
            pts.append(img.getpixel((x, y)))
    for y in range(max(0, y0 - pad), min(H, y1 + pad), max(1, (y1 - y0) // 20 or 1)):
        for x in (max(0, x0 - pad), min(W - 1, x1 + pad)):
            pts.append(img.getpixel((x, y)))
    if not pts:
        return "#ffffff"
    r = sorted(p[0] for p in pts)[len(pts) // 2]
    g = sorted(p[1] for p in pts)[len(pts) // 2]
    b = sorted(p[2] for p in pts)[len(pts) // 2]
    return "#%02x%02x%02x" % (r, g, b)


def _text_color_from_raster(img, rect_px) -> str:
    x0, y0, x1, y1 = [int(v) for v in rect_px]
    crop = img.crop((max(0, x0), max(0, y0), max(x0 + 1, x1), max(y0 + 1, y1))).convert("RGB")
    crop.thumbnail((200, 60))
    px = _pixels(crop)
    if not px:
        return "#000000"
    px.sort(key=lambda p: sum(p))
    dark = px[: max(1, len(px) // 8)]
    return "#%02x%02x%02x" % tuple(int(statistics.median(c[i] for c in dark)) for i in range(3))


def _raster_regions(img, text_boxes_px: list[tuple], scale: float, W: float, H: float) -> list[tuple[float, float, float, float]]:
    """Find non-text graphic regions (logos, signatures, seals) on a raster page via connected components."""
    from PIL import ImageFilter
    small_w = 520
    f = small_w / img.width
    sm = img.resize((small_w, max(1, int(img.height * f)))).convert("L")
    bg = statistics.median(_pixels(sm))
    mask = sm.point(lambda v: 255 if abs(v - bg) > 40 else 0)
    mask = mask.filter(ImageFilter.MaxFilter(5))
    w, h = mask.size
    data = _pixels(mask)
    # blank out text regions
    for (x0, y0, x1, y1) in text_boxes_px:
        for yy in range(max(0, int(y0 * f) - 1), min(h, int(y1 * f) + 2)):
            for xx in range(max(0, int(x0 * f) - 1), min(w, int(x1 * f) + 2)):
                data[yy * w + xx] = 0
    seen = bytearray(w * h)
    regions = []
    for start in range(w * h):
        if data[start] == 0 or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        minx = miny = 10 ** 9
        maxx = maxy = -1
        count = 0
        while stack:
            i = stack.pop()
            y, x = divmod(i, w)
            count += 1
            minx, maxx, miny, maxy = min(minx, x), max(maxx, x), min(miny, y), max(maxy, y)
            for j in (i - 1, i + 1, i - w, i + w):
                if 0 <= j < w * h and not seen[j] and data[j]:
                    if (j == i - 1 and x == 0) or (j == i + 1 and x == w - 1):
                        continue
                    seen[j] = 1
                    stack.append(j)
        bw, bh = maxx - minx + 1, maxy - miny + 1
        if count < 20 or (bw < 6 and bh < 6) or (bw < 6 and bh < 25) or (bh < 6 and bw < 25):
            continue
        if bw > 0.9 * w and bh > 0.9 * h:
            continue  # page border/frame
        if bw * bh > 0.5 * w * h:
            continue
        k = 1 / f / scale
        regions.append((minx * k, miny * k, (maxx + 1) * k, (maxy + 1) * k))
    return regions[:40]


def _analyze_raster(ctx: _Ctx, use_ocr: bool, ocr_lang: str) -> None:
    from . import ocr
    img, scale = _render_page_image(ctx.page, 200)
    text_boxes_px: list[tuple] = []
    if use_ocr:
        ok, msg = ocr.available()
        if not ok:
            ctx.warnings.append(msg)
        else:
            try:
                lines = ocr.ocr_lines(img, ocr_lang)
            except Exception as exc:
                ctx.warnings.append("Text recognition (OCR) failed on this page. You can still add fields manually.")
                log.warning("ocr failed: %s", exc)
                lines = []
            fid, _ = fontreg.resolve(fontreg.DEFAULT_FAMILY)
            m = _measurer_for(fid)
            for ln in lines:
                x0, y0, x1, y1 = ln["bbox"]
                text_boxes_px.append((x0, y0, x1, y1))
                rect = fitz.Rect(x0 / scale, y0 / scale, x1 / scale, y1 / scale)
                txt = ln["text"]
                has_desc = any(c in "gjpqy,;()[]{}" for c in txt)
                has_tall = any(c.isupper() or c.isdigit() or c in "bdfhklt'\"!?" for c in txt)
                em_frac = (0.72 if has_tall else 0.52) + (0.22 if has_desc else 0.0)
                size = max(5.0, rect.height / em_frac)
                key = new_id("o")
                cover = _sample_cover_color(img, (x0, y0, x1, y1))
                pad_v = rect.height * 0.18 + 1.5
                ctx.origins[key] = {"kind": "raster", "bbox": [rect.x0 - 2, rect.y0 - pad_v, rect.x1 + 2, rect.y1 + pad_v], "cover": cover}
                tw = m.width(txt, size)
                cx = (rect.x0 + rect.x1) / 2
                align = "center" if abs(cx - ctx.W / 2) < 0.03 * ctx.W else "left"
                box_w = max(rect.width, tw) + 2
                baseline = rect.y1 - (0.22 * size if has_desc else 0.0)
                top, height = _box_from_baseline(baseline, size, 1.2, m)
                ctx.elements.append({
                    "id": new_id("e"), "type": "text", "name": "", "role": "text",
                    "x": round(cx - box_w / 2 if align == "center" else rect.x0 - 1, 2), "y": round(top, 2),
                    "width": round(box_w, 2), "height": round(height, 2), "rotation": 0, "opacity": 1,
                    "locked": False, "visible": True, "text": ln["text"], "fontFamily": fontreg.DEFAULT_FAMILY,
                    "bold": False, "italic": False, "underline": False, "fontSize": round(size, 1),
                    "color": _text_color_from_raster(img, (x0, y0, x1, y1)), "align": align, "vAlign": "top",
                    "lineHeight": 1.2, "letterSpacing": 0, "wrap": False, "autoFit": False, "minFontSize": 6,
                    "bgColor": None, "strokeColor": None, "strokeWidth": 0, "shadow": None, "detached": False,
                    "origin": {"key": key, "kind": "raster", "method": "ocr", "bbox": [round(v, 2) for v in rect],
                               "confidence": round(ln["conf"] / 100, 2), "cover": cover},
                })
    try:
        regions = _raster_regions(img, text_boxes_px, scale, ctx.W, ctx.H)
    except Exception as exc:
        log.warning("region detection failed: %s", exc)
        regions = []
    for (x0, y0, x1, y1) in regions:
        rect = fitz.Rect(x0, y0, x1, y1) & ctx.page.rect
        if (rect.width < 8 or rect.height < 8) and not _thin(rect):
            continue
        crop = img.crop((int(rect.x0 * scale), int(rect.y0 * scale), int(rect.x1 * scale), int(rect.y1 * scale)))
        buf = io.BytesIO()
        crop.save(buf, "PNG")
        aid = _save_asset(ctx.dir, buf.getvalue(), "png")
        cover = _sample_cover_color(img, (rect.x0 * scale, rect.y0 * scale, rect.x1 * scale, rect.y1 * scale))
        key = new_id("o")
        ctx.origins[key] = {"kind": "raster", "bbox": [rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1], "cover": cover}
        stats = _image_stats(buf.getvalue())
        ctx.elements.append({
            "id": new_id("e"), "type": "image", "name": "", "role": "image",
            "x": round(rect.x0, 2), "y": round(rect.y0, 2), "width": round(rect.width, 2), "height": round(rect.height, 2),
            "rotation": 0, "opacity": 1, "locked": False, "visible": True, "assetId": aid, "keepRatio": True,
            "flipX": False, "flipY": False, "crop": None, "detached": False,
            "origin": {"key": key, "kind": "raster", "method": "image-analysis", "bbox": [round(v, 2) for v in rect],
                       "confidence": 0.6, "cover": cover, "bw": round(stats["bw"], 3), "detachable": True},
        })


# ----------------------------------------------------------------------------- classification
def _bbox(el) -> fitz.Rect:
    return fitz.Rect(el["origin"]["bbox"]) if el.get("origin") else fitz.Rect(el["x"], el["y"], el["x"] + el["width"], el["y"] + el["height"])


def _make_dynamic(ctx: _Ctx, el: dict, token_text: str, role: str, widen: bool = True) -> None:
    el["text"] = token_text
    el["role"] = role
    el["detached"] = True
    el["wrap"] = False
    el["autoFit"] = True
    el["minFontSize"] = max(6, round(el["fontSize"] * 0.45, 1))
    if widen and el.get("rotation", 0) == 0:
        cx = el["x"] + el["width"] / 2 if el["align"] == "center" else None
        target = ctx.W * (0.72 if role == "name" else 0.5)
        if el["align"] == "center":
            cx = cx if cx is not None else ctx.W / 2
            w = min(target, 2 * min(cx, ctx.W - cx) - 10)
            el["width"] = round(max(el["width"], w), 2)
            el["x"] = round(cx - el["width"] / 2, 2)
        elif el["align"] == "left":
            el["width"] = round(max(el["width"], min(target, ctx.W - el["x"] - 20)), 2)
        elif el["align"] == "right":
            right = el["x"] + el["width"]
            el["width"] = round(max(el["width"], min(target, right - 20)), 2)
            el["x"] = round(right - el["width"], 2)
        el["height"] = round(el["height"] * 1.15, 2)
        el["y"] = round(el["y"] - el["height"] * 0.065, 2)
        el["vAlign"] = "middle"


def cert_number_hint(value: str) -> dict[str, Any] | None:
    """Derive a numbering format from a sample certificate number printed on the template."""
    v = (value or "").strip()
    if not v:
        return None
    m = re.match(r"^(.*?)([Xx#]{2,})([^Xx#]*)$", v)
    if m and not re.search(r"\d", m.group(2)):
        return {"format": m.group(1) + "{SEQ}" + m.group(3), "start": 1, "digits": len(m.group(2)), "sample": v}
    m = re.match(r"^(.*?)(\d+)(\D*)$", v)
    if m:
        return {"format": m.group(1) + "{SEQ}" + m.group(3), "start": int(m.group(2)), "digits": len(m.group(2)), "sample": v}
    return None


def _detect_cert_number(ctx: _Ctx, texts: list[dict]) -> None:
    """Find a certificate ID / number section and turn its value into {CERTIFICATE_NUMBER}.

    Handles: "Certificate ID: CERT-2026-0001" (sample value), "Cert No: ______" / a bare label with empty
    space (new field placed next to it) and a label with its value in a separate text block (right or below).
    """
    for lab in texts:
        if lab["role"] != "text" or "{" in lab["text"] or "\n" in lab["text"]:
            continue
        t = lab["text"]
        mm = CERTNO_LABEL_RE.search(t)
        if not mm or mm.start() > 25:
            continue
        rest = t[mm.end():].strip()
        reason = f"certificate ID label '{t[mm.start():mm.end()].strip()}'"
        if rest and CERTNO_VALUE_RE.match(rest) and not BLANK_VALUE_RE.match(rest):
            # sample value printed after the label -> replace just the value
            ctx.cert_hint = ctx.cert_hint or cert_number_hint(rest)
            _make_dynamic(ctx, lab, t[:mm.end()].rstrip() + " {CERTIFICATE_NUMBER}", "certno")
            lab["origin"]["reason"] = reason
            lab["origin"]["confidence"] = 0.9
            continue
        if rest and not BLANK_VALUE_RE.match(rest):
            continue  # a sentence that merely mentions a certificate number
        lb = _bbox(lab)
        size = lab["fontSize"]
        # value in a separate text block to the right (same line) or directly below
        cands = []
        for v in texts:
            if v is lab or v["role"] != "text" or "\n" in v["text"]:
                continue
            vb = _bbox(v)
            val = v["text"].strip()
            if not (CERTNO_VALUE_RE.match(val) or (BLANK_VALUE_RE.match(val) and "_" in val)):
                continue
            same_line = abs(vb.y1 - lb.y1) < 0.6 * size and 0 <= vb.x0 - lb.x1 < 220
            below = 0 <= vb.y0 - lb.y1 < 2.2 * size and min(vb.x1, lb.x1) - max(vb.x0, lb.x0) > -10
            if same_line or below:
                cands.append((0 if same_line else 1, vb.x0 - lb.x1 if same_line else vb.y0 - lb.y1, v))
        lab["role"] = "label"
        if cands:
            cands.sort(key=lambda c: (c[0], c[1]))
            v = cands[0][2]
            if not BLANK_VALUE_RE.match(v["text"].strip()):
                ctx.cert_hint = ctx.cert_hint or cert_number_hint(v["text"].strip())
            _make_dynamic(ctx, v, "{CERTIFICATE_NUMBER}", "certno", widen=False)
            v["align"] = "left" if cands[0][0] == 0 else v["align"]
            v["width"] = round(max(v["width"], min(200.0, ctx.W - v["x"] - 15)), 2) if v["align"] == "left" else v["width"]
            v["origin"]["reason"] = reason
            v["origin"]["confidence"] = 0.85
            continue
        # nothing after the label -> new field to the right (or below if the line is full)
        fid, _ = fontreg.resolve(lab["fontFamily"], lab["bold"], lab["italic"])
        m = _measurer_for(fid)
        label_text = re.sub(r"[_.\-–\s]+$", "", t)
        label_w = m.width(label_text + " ", size, lab.get("letterSpacing") or 0)
        if lab.get("rotation"):
            continue
        if lab["align"] == "left" or lab["align"] == "center":
            x = (lb.x0 if lab["align"] == "left" else lb.x0) + label_w + 2
        else:
            x = lb.x1 + 4
        w = min(200.0, ctx.W - x - 15)
        if w >= 70:
            fx, fy, fw, align = x, lab["y"], w, "left"
        else:
            fx, fy, fw, align = lb.x0, lab["y"] + lab["height"], max(120.0, lb.width), "left"
        if label_text != t:
            # the label contained a blank line "____" – remove it from the background, keep the label text
            lab["text"] = label_text
            lab["detached"] = True
        ctx.elements.append({
            "id": new_id("e"), "type": "text", "name": "Certificate ID", "role": "certno",
            "x": round(fx, 2), "y": round(fy, 2), "width": round(fw, 2), "height": lab["height"], "rotation": 0,
            "opacity": 1, "locked": False, "visible": True, "text": "{CERTIFICATE_NUMBER}", "fontFamily": lab["fontFamily"],
            "bold": lab["bold"], "italic": lab["italic"], "underline": False, "fontSize": size, "color": lab["color"],
            "align": align, "vAlign": "top", "lineHeight": lab["lineHeight"], "letterSpacing": 0, "wrap": False,
            "autoFit": True, "minFontSize": max(5, round(size * 0.6, 1)), "bgColor": None, "strokeColor": None,
            "strokeWidth": 0, "shadow": None, "detached": True, "origin": None,
            "detection": {"reason": reason + " with empty space", "confidence": 0.75},
        })


def _thin(bb: fitz.Rect) -> bool:
    return bb.height <= 10 and bb.width > 60 and bb.width / max(bb.height, 0.1) > 12


def _classify(ctx: _Ctx) -> None:
    W, H = ctx.W, ctx.H
    texts = [e for e in ctx.elements if e["type"] == "text"]
    images = [e for e in ctx.elements if e["type"] == "image"]
    vectors = [e for e in ctx.elements if e["type"] == "vector"]
    sizes = sorted((e["fontSize"] for e in texts), reverse=True)
    big = sizes[0] if sizes else 0

    _detect_cert_number(ctx, texts)

    # placeholders
    for e in texts:
        if e["role"] == "certno":
            continue
        t = e["text"]
        replaced = t
        found_keys = []
        for rx in PLACEHOLDER_RES:
            def rep(mm):
                k = _std_key(mm.group(1))
                found_keys.append(k)
                return "{" + k + "}"
            replaced = rx.sub(rep, replaced)
        if found_keys:
            role = {"NAME": "name", "ID_NUMBER": "id", "COURSE_NAME": "course", "DATE": "date", "VENUE": "venue",
                    "TRAINER": "trainer", "CERTIFICATE_NUMBER": "certno"}.get(found_keys[0], "custom")
            _make_dynamic(ctx, e, replaced, role, widen=role in ("name", "id", "course", "certno"))
            e["origin"]["confidence"] = 0.98
            e["origin"]["reason"] = "placeholder"
            for k in found_keys:
                if k not in ("NAME", "ID_NUMBER", "CERTIFICATE_NUMBER"):
                    ctx.globals.setdefault(k, "")
            continue
        if NAME_SAMPLE_RE.match(t):
            _make_dynamic(ctx, e, "{NAME}", "name")
            e["origin"]["confidence"] = 0.9
            e["origin"]["reason"] = "sample name text"
            continue
        m = ID_VALUE_RE.search(t)
        if m and (ID_LABEL_RE.search(t) or len(t.strip()) <= 22):
            e2 = t[:m.start()] + "{ID_NUMBER}" + t[m.end():]
            _make_dynamic(ctx, e, e2, "id")
            e["origin"]["confidence"] = 0.85
            e["origin"]["reason"] = "ID number pattern"
            continue
        if ID_LABEL_RE.fullmatch(t.strip()) or re.fullmatch(r"(ic|no\.?\s*k/?p|nric|id)\s*(no\.?|number)?\s*:?\s*_*", t.strip(), re.I):
            if re.search(r"_{3,}", t) or t.strip().endswith(":"):
                lab = re.sub(r"_{3,}", "", t).rstrip()
                _make_dynamic(ctx, e, lab + " {ID_NUMBER}", "id", widen=True)
                e["origin"]["reason"] = "ID label"
                continue

    # titles, anchors & sample names
    for e in texts:
        if e["role"] != "text":
            continue
        t = e["text"]
        bb = _bbox(e)
        if TITLE_RE.search(t) and e["fontSize"] >= 0.7 * big and bb.y0 < 0.5 * H and len(t) < 60:
            e["role"] = "title"
        elif e["fontSize"] >= 0.6 * big and bb.y0 < 0.4 * H and len(t) < 60 and TITLE_RE.search(t) is None and e["fontSize"] > 14 and any(x["role"] == "title" for x in texts):
            e["role"] = "subtitle"
    anchors = [e for e in texts if e["role"] == "text" and ANCHOR_RE.search(e["text"])]
    has_name = any(e["role"] == "name" for e in texts)
    for a in anchors:
        a["role"] = "label"
        if has_name:
            break
        ab = _bbox(a)
        below = [e for e in ctx.elements if e is not a and _bbox(e).y0 >= ab.y1 - 1 and e["role"] not in ("background", "border")
                 and min(_bbox(e).x1, W) - max(_bbox(e).x0, 0) > 0
                 and (_bbox(e).x0 < ab.x1 + 40 and _bbox(e).x1 > ab.x0 - 40 or e["type"] == "text" and e["align"] == "center")]
        below.sort(key=lambda e: _bbox(e).y0)
        nxt_text = next((e for e in below if e["type"] == "text"), None)
        if nxt_text is not None:
            nt = nxt_text["text"]
            nb = _bbox(nxt_text)
            gap = nb.y0 - ab.y1
            words = len(nt.split())
            is_script = bool(SCRIPT_FONT_RE.search(nxt_text["origin"].get("pdfFont", "") if nxt_text.get("origin") else ""))
            if (gap < 3 * a["fontSize"] and words <= 7 and sum(c.isalpha() for c in nt) >= 0.7 * len(nt.replace(" ", ""))
                    and (nxt_text["fontSize"] >= 1.25 * a["fontSize"] or is_script) and "\n" not in nt
                    and not COMPLETED_RE.search(nt)):
                _make_dynamic(ctx, nxt_text, "{NAME}", "name")
                nxt_text["origin"]["confidence"] = 0.8
                nxt_text["origin"]["reason"] = "sample name after '%s'" % a["text"][-30:]
                has_name = True
                break
        # blank gap below the anchor?
        next_y = _bbox(nxt_text).y0 if nxt_text is not None else min(H * 0.85, ab.y1 + 120)
        gap = next_y - ab.y1
        if gap > 2.2 * a["fontSize"]:
            line_like = vectors + [im for im in images if _thin(_bbox(im))]
            lines_in_gap = [v for v in line_like if (v["role"] == "line" or v["type"] == "image") and ab.y1 < _bbox(v).y0 < next_y and _bbox(v).width > 60]
            fid, _ = fontreg.resolve(a["fontFamily"], True, False)
            m = _measurer_for(fid)
            if lines_in_gap:
                ln = _bbox(lines_in_gap[0])
                field_bottom = ln.y0 - 3
                cx = (ln.x0 + ln.x1) / 2
                width = max(ln.width, W * 0.5)
                height = min(field_bottom - ab.y1 - 4, 60)
                top = field_bottom - height
            else:
                height = min(gap * 0.6, 60)
                top = ab.y1 + (gap - height) / 2
                cx = (ab.x0 + ab.x1) / 2 if a["align"] == "center" else W / 2
                width = W * 0.7
            width = min(width, 2 * min(cx, W - cx) - 10)
            size = round(max(14, min(40, height / 1.3, a["fontSize"] * 2)), 1)
            if height < 10:
                continue
            ctx.elements.append({
                "id": new_id("e"), "type": "text", "name": "Participant Name", "role": "name",
                "x": round(cx - width / 2, 2), "y": round(top, 2), "width": round(width, 2), "height": round(height, 2),
                "rotation": 0, "opacity": 1, "locked": False, "visible": True, "text": "{NAME}",
                "fontFamily": a["fontFamily"], "bold": True, "italic": False, "underline": False, "fontSize": size,
                "color": a["color"], "align": "center", "vAlign": "middle", "lineHeight": 1.2, "letterSpacing": 0,
                "wrap": False, "autoFit": True, "minFontSize": 10, "bgColor": None, "strokeColor": None, "strokeWidth": 0,
                "shadow": None, "detached": True, "origin": None,
                "detection": {"reason": "blank space after '%s'" % a["text"][-40:], "confidence": 0.7},
            })
            has_name = True
            break

    # course / date / venue / trainer / organization / signature text / footer
    name_el = next((e for e in ctx.elements if e.get("role") == "name"), None)
    for e in texts:
        if e["role"] != "text":
            continue
        t = e["text"]
        bb = _bbox(e)
        if DATE_RE.search(t) and len(t) < 80:
            e["role"] = "date"
            e["suggest"] = "DATE"
            ctx.globals.setdefault("DATE", DATE_RE.search(t).group(0))
        elif TRAINER_RE.search(t) and bb.y0 > 0.4 * H:
            e["role"] = "trainer"
        elif VENUE_RE.search(t) and len(t) < 120:
            e["role"] = "venue"
        elif SIGN_RE.search(t) and bb.y0 > 0.55 * H and len(t) < 60:
            e["role"] = "signature_text"
        elif ORG_RE.search(t) and len(t) < 100:
            e["role"] = "organization"
        elif bb.y0 > 0.9 * H and e["fontSize"] <= 10:
            e["role"] = "footer"
    if name_el is not None:
        nb = _bbox(name_el)
        after = sorted([e for e in texts if e["role"] in ("text",) and _bbox(e).y0 > nb.y1 - 2 and _bbox(e).y0 < nb.y1 + 0.3 * H], key=lambda e: _bbox(e).y0)
        for i, e in enumerate(after):
            if COMPLETED_RE.search(e["text"]) and e["fontSize"] < (name_el["fontSize"] or 99):
                e["role"] = "label"
                nxt = after[i + 1] if i + 1 < len(after) else None
                if nxt is not None and (nxt["fontSize"] >= e["fontSize"] * 1.1 or nxt["bold"]) and len(nxt["text"]) < 150:
                    nxt["role"] = "course"
                    nxt["suggest"] = "COURSE_NAME"
                    ctx.globals.setdefault("COURSE_NAME", nxt["text"].replace("\n", " "))
                break
        else:
            for e in after:
                if (e["bold"] or e["fontSize"] > 13) and len(e["text"]) < 150 and e["role"] == "text":
                    e["role"] = "course"
                    e["suggest"] = "COURSE_NAME"
                    ctx.globals.setdefault("COURSE_NAME", e["text"].replace("\n", " "))
                    break

    # images
    area = W * H
    sig_lines = [v for v in vectors if v["role"] == "line" and _bbox(v).y0 > 0.5 * H]
    sig_texts = [t for t in texts if t["role"] == "signature_text"]
    for im in images:
        bb = _bbox(im)
        ar = bb.width / max(bb.height, 0.1)
        a_frac = bb.width * bb.height / area
        bw = im["origin"].get("bw", 0)
        if _thin(bb):
            im["role"] = "line"
        elif a_frac > 0.6:
            im["role"] = "background"
        elif 0.85 < ar < 1.18 and bw > 0.92 and a_frac < 0.05 and im["origin"].get("method") != "image-analysis":
            im["role"] = "qr"
        elif bb.y1 < 0.42 * H and a_frac < 0.2:
            im["role"] = "logo"
        elif bb.y0 > 0.45 * H and ar > 1.2 and (any(abs(_bbox(l).y0 - bb.y1) < 40 and _bbox(l).x0 - 30 < bb.x0 + bb.width / 2 < _bbox(l).x1 + 30 for l in sig_lines)
                                                  or any(abs(_bbox(t).y0 - bb.y1) < 60 and abs((_bbox(t).x0 + _bbox(t).x1) / 2 - (bb.x0 + bb.x1) / 2) < 120 for t in sig_texts)):
            im["role"] = "signature"
        elif bb.y0 > 0.5 * H and ar > 1.8 and a_frac < 0.06:
            im["role"] = "signature"
        elif a_frac > 0.25:
            im["role"] = "watermark"
        else:
            im["role"] = "image"
    # vector lines near signatures
    for v in vectors:
        if v["role"] == "line" and _bbox(v).y0 > 0.55 * H:
            v["role"] = "line"
        if v["role"] == "decoration":
            bb = _bbox(v)
            if bb.x0 < 0.08 * W and bb.x1 > 0.92 * W or bb.y0 < 0.08 * H and bb.y1 > 0.92 * H:
                v["role"] = "border"

    # names
    counts: dict[str, int] = {}
    for e in ctx.elements:
        if e.get("name"):
            continue
        label = ROLE_LABELS.get(e["role"], e["role"].title())
        if e["type"] == "text" and e["role"] in ("text", "label"):
            label = (e["text"].replace("\n", " ")[:28] + ("…" if len(e["text"]) > 28 else ""))
        counts[label] = counts.get(label, 0) + 1
        e["name"] = label if counts[label] == 1 else f"{label} {counts[label]}"


def _order(ctx: _Ctx) -> None:
    rank = {"background": 0, "watermark": 1, "section": 2, "border": 3, "decoration": 4, "line": 5}
    def key(e):
        if e["type"] == "image" and e["role"] in ("background", "watermark"):
            return (rank[e["role"]], 0)
        if e["type"] == "vector":
            return (rank.get(e["role"], 4), 1)
        if e["type"] == "image":
            return (6, 0)
        return (7, 0)
    ctx.elements.sort(key=key)


def analyze(project_dir: Path, use_ocr: bool = True, mode: str = "hybrid", ocr_lang: str = "eng",
            page_indices: list[int] | None = None) -> dict[str, Any]:
    """Analyse ``template.pdf`` in the project directory. Returns pages, globals, report."""
    tpl = project_dir / "template.pdf"
    if not tpl.exists():
        raise UserError("Upload a PDF template first.")
    doc = fitz.open(tpl)
    embedded = extract_embedded_fonts(doc, project_dir)
    all_origins: dict[str, Any] = {}
    try:
        all_origins = json.loads((project_dir / "analysis.json").read_text("utf-8")).get("origins", {})
    except Exception:
        all_origins = {}
    pages_out = []
    globals_found: dict[str, str] = {}
    report = []
    cert_hint: dict[str, Any] | None = None
    for page in doc:
        if page_indices is not None and page.number not in page_indices:
            continue
        ctx = _Ctx(doc, project_dir, page)
        kind = page_kind(page)
        try:
            if kind in ("native", "mixed"):
                _extract_text(ctx, embedded)
                _extract_images(ctx)
                _extract_vectors(ctx)
                if kind == "mixed" and use_ocr and not any(e["type"] == "text" for e in ctx.elements):
                    _analyze_raster(ctx, use_ocr, ocr_lang)
            else:
                _analyze_raster(ctx, use_ocr, ocr_lang)
            _classify(ctx)
            _order(ctx)
        except UserError:
            raise
        except Exception as exc:
            log.exception("analysis failed on page %s", page.number)
            ctx.warnings.append(f"Automatic analysis partly failed on page {page.number + 1}: {exc}")
        if mode == "full":
            for e in ctx.elements:
                if e.get("origin") and e["origin"].get("detachable", True) and e["origin"]["kind"] != "raster":
                    e["detached"] = True
        all_origins.update(ctx.origins)
        cert_hint = cert_hint or ctx.cert_hint
        for k, v in ctx.globals.items():
            if v and not globals_found.get(k):
                globals_found[k] = v
            globals_found.setdefault(k, v)
        counts: dict[str, int] = {}
        for e in ctx.elements:
            counts[e["type"]] = counts.get(e["type"], 0) + 1
        report.append({"page": page.number, "kind": kind, "counts": counts, "warnings": ctx.warnings,
                       "hasName": any(e.get("role") == "name" for e in ctx.elements),
                       "hasCertNo": any("{CERTIFICATE_NUMBER}" in (e.get("text") or e.get("content") or "") for e in ctx.elements),
                       "hasId": any(e.get("role") == "id" for e in ctx.elements)})
        bg_type = "source"
        if mode == "full" and kind == "native":
            bg_type = "none"
        pages_out.append({
            "id": new_id("pg"), "name": "", "width": round(ctx.W, 2), "height": round(ctx.H, 2),
            "background": {"type": bg_type, "sourcePage": page.number, "color": "#ffffff", "removed": []},
            "kind": kind, "elements": ctx.elements, "pageMode": "dynamic" if any(e.get("detached") and "{" in (e.get("text") or "") for e in ctx.elements) else "static",
        })
    for p in pages_out:
        p["background"]["removed"] = [e["origin"]["key"] for e in p["elements"] if e.get("origin") and e.get("detached")]
    (project_dir / "analysis.json").write_text(json.dumps({"origins": all_origins, "embeddedFonts": embedded}), "utf-8")
    return {"pages": pages_out, "globals": globals_found, "report": report, "certNumberHint": cert_hint,
            "projectFontIds": [v["fontId"] for v in embedded.values()]}


def blank_pages(project_dir: Path) -> list[dict[str, Any]]:
    """Template pages with original backgrounds but no detected elements (Manual Editing)."""
    doc = fitz.open(project_dir / "template.pdf")
    return [{"id": new_id("pg"), "name": "", "width": round(p.rect.width, 2), "height": round(p.rect.height, 2),
             "background": {"type": "source", "sourcePage": p.number, "color": "#ffffff", "removed": []},
             "kind": page_kind(p), "elements": [], "pageMode": "static"} for p in doc]


# ----------------------------------------------------------------------------- background cleaning
def clean_background(project_dir: Path, source_page: int, removed: list[str]) -> fitz.Document:
    """Return a 1-page document of ``template.pdf[source_page]`` with removed elements erased."""
    cache_dir = project_dir / "cache"
    cache_dir.mkdir(exist_ok=True)
    import hashlib
    tpl = project_dir / "template.pdf"
    stamp = f"{tpl.stat().st_mtime_ns}:{source_page}:{','.join(sorted(removed))}"
    h = hashlib.sha1(stamp.encode()).hexdigest()[:16]
    cached = cache_dir / f"bg_{h}.pdf"
    if cached.exists():
        return fitz.open(cached)
    src = fitz.open(tpl)
    if source_page < 0 or source_page >= src.page_count:
        raise UserError("Template page not found.")
    out = fitz.open()
    out.insert_pdf(src, from_page=source_page, to_page=source_page)
    page = out[0]
    if removed:
        try:
            origins = json.loads((project_dir / "analysis.json").read_text("utf-8")).get("origins", {})
        except Exception:
            origins = {}
        items = [origins[k] for k in removed if k in origins]
        text_items = [o for o in items if o["kind"] == "text"]
        vec_items = [o for o in items if o["kind"] == "vector"]
        img_items = [o for o in items if o["kind"] == "image"]
        raster_items = [o for o in items if o["kind"] == "raster"]
        if text_items:
            for o in text_items:
                for r in o["rects"]:
                    rr = fitz.Rect(r)
                    h_ = rr.height
                    band = fitz.Rect(rr.x0 + 0.3, rr.y0 + 0.3 * h_, rr.x1 - 0.3, rr.y1 - 0.3 * h_)
                    if band.is_empty:
                        band = rr
                    page.add_redact_annot(band, fill=False, cross_out=False)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                                  text=fitz.PDF_REDACT_TEXT_REMOVE)
        if vec_items:
            for o in vec_items:
                page.add_redact_annot(fitz.Rect(o["bbox"]), fill=False, cross_out=False)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                                  text=fitz.PDF_REDACT_TEXT_NONE)
        for o in img_items:
            if o.get("xref"):
                try:
                    page.delete_image(o["xref"])
                except Exception as exc:
                    log.warning("delete_image failed: %s", exc)
        for o in raster_items:
            col = o.get("cover") or "#ffffff"
            from .util import hex_to_rgb
            page.draw_rect(fitz.Rect(o["bbox"]), color=None, fill=hex_to_rgb(col), overlay=True)
    out.save(cached, garbage=3, deflate=True)
    out.close()
    return fitz.open(cached)
