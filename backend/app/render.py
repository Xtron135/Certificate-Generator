"""Certificate renderer: turns the document model into PDF pages with PyMuPDF.

Coordinates: points, origin top-left, y down. An element is positioned by its top-left corner
(x, y), has a width/height and is rotated clockwise by ``rotation`` degrees around (x, y) — the
same convention as the Konva editor.
"""
from __future__ import annotations

import io
import math
import re
from pathlib import Path
from typing import Any

import pymupdf as fitz

from . import codes, fields, fonts
from .pdf_engine import clean_background
from .textlayout import Measurer, layout_text
from .util import UserError, hex_to_rgb, log

_PATH_TOKEN = re.compile(r"[MLCZmlcz]|-?\d*\.?\d+(?:e-?\d+)?")


def parse_svg_path(d: str) -> list[tuple]:
    toks = _PATH_TOKEN.findall(d or "")
    out: list[tuple] = []
    i = 0
    cmd = None
    while i < len(toks):
        t = toks[i]
        if t in "MLCZmlcz":
            cmd = t.upper()
            i += 1
            if cmd == "Z":
                out.append(("Z",))
            continue
        if cmd in ("M", "L"):
            out.append((cmd, float(toks[i]), float(toks[i + 1])))
            i += 2
            if cmd == "M":
                cmd = "L"
        elif cmd == "C":
            out.append(("C", *[float(v) for v in toks[i:i + 6]]))
            i += 6
        else:
            i += 1
    return out


def _morph(el: dict[str, Any]):
    rot = float(el.get("rotation") or 0)
    if abs(rot) < 1e-6:
        return None
    px, py = el.get("_pivot") or (el["x"], el["y"])
    return (fitz.Point(float(px), float(py)), fitz.Matrix(-rot))


def _rot_aabb(x: float, y: float, w: float, h: float, rot: float) -> fitz.Rect:
    a = math.radians(rot)
    c, s = math.cos(a), math.sin(a)
    pts = [(x, y), (x + w * c, y + w * s), (x - h * s, y + h * c), (x + w * c - h * s, y + w * s + h * c)]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return fitz.Rect(min(xs), min(ys), max(xs), max(ys))


def _dashes(el) -> str | None:
    d = el.get("dash")
    if not d:
        return None
    try:
        return "[" + " ".join(str(float(v)) for v in d) + "] 0"
    except Exception:
        return None


class Renderer:
    def __init__(self, project_dir: Path, project: dict[str, Any]):
        self.dir = project_dir
        self.project = project
        self.pages: list[dict] = project.get("template", {}).get("pages", [])
        self._measurers: dict[str, Measurer] = {}
        self._img_cache: dict[tuple, bytes] = {}
        self._chunk_cache: dict[tuple, fitz.Document] = {}
        self._img_xrefs: dict[tuple, int] = {}
        self.overridden: set[str] = set()
        for p in project.get("participants", []) or []:
            for k, v in (p.get("overrides") or {}).items():
                if v:
                    self.overridden.add(k)

    # ------------------------------------------------------------------ helpers
    def measurer(self, font_id: str) -> Measurer:
        m = self._measurers.get(font_id)
        if m is None:
            f = fonts.get_font(font_id)
            m = Measurer(fonts.font_metrics(font_id), fallback=lambda ch, f=f: f.glyph_advance(ord(ch)))
            self._measurers[font_id] = m
        return m

    def asset_path(self, asset_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", asset_id or ""):
            raise UserError("Invalid image reference.")
        for ext in ("png", "jpg", "jpeg", "webp", "gif", "bmp"):
            p = self.dir / "assets" / f"{asset_id}.{ext}"
            if p.exists():
                return p
        raise UserError("An image used in the certificate is missing.", asset_id)

    def is_dynamic(self, el: dict) -> bool:
        return fields.element_is_dynamic(el) or el["id"] in self.overridden

    @staticmethod
    def visible_elements(page: dict) -> list[dict]:
        return [e for e in page.get("elements", []) if e.get("visible", True) and (not e.get("origin") or e.get("detached"))]

    @staticmethod
    def merged(el: dict, participant: dict | None) -> dict:
        if participant:
            ov = (participant.get("overrides") or {}).get(el["id"])
            if ov:
                return {**el, **ov}
        return el

    # ------------------------------------------------------------------ chunks
    def chunks(self, page: dict) -> list[tuple[str, list[dict]]]:
        out: list[tuple[str, list[dict]]] = [("static", [])]
        for el in self.visible_elements(page):
            kind = "dynamic" if self.is_dynamic(el) else "static"
            if out[-1][0] == kind:
                out[-1][1].append(el)
            else:
                out.append((kind, [el]))
        return out

    def static_chunk(self, page: dict, ci: int, els: list[dict], with_background: bool) -> fitz.Document:
        key = (page["id"], ci)
        d = self._chunk_cache.get(key)
        if d is not None:
            return d
        d = fitz.open()
        p = d.new_page(width=float(page["width"]), height=float(page["height"]))
        if with_background:
            self.draw_background(p, page)
        ctx = fields.build_context(self.project, None, 0)
        for el in els:
            self.draw_element(p, el, ctx, [])
        self._chunk_cache[key] = d
        return d

    def draw_background(self, p: fitz.Page, page: dict) -> None:
        bg = page.get("background") or {}
        t = bg.get("type", "none")
        if t == "color":
            col = hex_to_rgb(bg.get("color") or "#ffffff")
            if col:
                p.draw_rect(p.rect, color=None, fill=col, overlay=True)
        elif t == "source":
            src = clean_background(self.dir, int(bg.get("sourcePage", 0)), list(bg.get("removed") or []))
            p.show_pdf_page(p.rect, src, 0, keep_proportion=False)

    # ------------------------------------------------------------------ public
    def render_page(self, out: fitz.Document, page: dict, participant: dict | None, index: int,
                    warnings: list[str] | None = None) -> fitz.Page:
        p = out.new_page(width=float(page["width"]), height=float(page["height"]))
        if page.get("pageMode") == "blank":
            return p
        ctx = fields.build_context(self.project, participant, index)
        for ci, (kind, els) in enumerate(self.chunks(page)):
            if kind == "static":
                if ci == 0 or els:
                    chunk = self.static_chunk(page, ci, els, with_background=(ci == 0))
                    if ci == 0 and not els and (page.get("background") or {}).get("type", "none") == "none":
                        continue
                    p.show_pdf_page(p.rect, chunk, 0, keep_proportion=False)
            else:
                for el in els:
                    self.draw_element(p, self.merged(el, participant), ctx, warnings)
        return p

    def render_certificate(self, out: fitz.Document, participant: dict | None, index: int,
                           warnings: list[str] | None = None) -> int:
        n = 0
        for page in self.pages:
            self.render_page(out, page, participant, index, warnings)
            n += 1
        return n

    # ------------------------------------------------------------------ elements
    def draw_element(self, p: fitz.Page, el: dict, ctx: dict[str, str], warnings: list[str] | None) -> None:
        t = el.get("type")
        try:
            if t == "text":
                missing: list[str] = []
                text = fields.substitute(el.get("text", ""), ctx, missing)
                if warnings is not None and missing:
                    warnings.append(f"{el.get('name') or 'Text'}: missing value for {', '.join(sorted(set(missing)))}")
                self.draw_text(p, el, text, warnings)
            elif t == "image":
                self.draw_image(p, el)
            elif t in ("rect", "ellipse", "line", "arrow", "polygon"):
                self.draw_shape(p, el)
            elif t == "vector":
                self.draw_vector(p, el)
            elif t == "qr":
                self.draw_qr(p, el, fields.substitute(el.get("content", ""), ctx))
            elif t == "barcode":
                self.draw_barcode(p, el, fields.substitute(el.get("content", ""), ctx))
        except UserError:
            raise
        except Exception as exc:
            log.exception("failed to draw element %s", el.get("id"))
            raise UserError(f"Could not draw '{el.get('name') or t}'.", str(exc))

    # text ----------------------------------------------------------------
    def draw_text(self, p: fitz.Page, el: dict, text: str, warnings: list[str] | None = None) -> None:
        fid, fwarn = fonts.resolve(el.get("fontFamily") or fonts.DEFAULT_FAMILY, bool(el.get("bold")), bool(el.get("italic")))
        if warnings is not None:
            warnings.extend(fwarn)
        font = fonts.get_font(fid)
        m = self.measurer(fid)
        lay = layout_text(el, text, m)
        if warnings is not None and lay.overflow and text.strip():
            warnings.append(f"{el.get('name') or 'Text'}: text does not fit its box")
        x, y = float(el["x"]), float(el["y"])
        w, h = float(el["width"]), float(el["height"])
        morph = _morph(el)
        opacity = float(el.get("opacity", 1) if el.get("opacity") is not None else 1)
        bg = hex_to_rgb(el.get("bgColor")) if el.get("bgColor") else None
        if bg:
            sh = p.new_shape()
            sh.draw_rect(fitz.Rect(x, y, x + w, y + h))
            sh.finish(color=None, fill=bg, fill_opacity=opacity, morph=morph, width=0)
            sh.commit()
        size = lay.font_size
        ls = float(el.get("letterSpacing") or 0)

        def write(dx: float, dy: float, color, op: float):
            tw = fitz.TextWriter(p.rect)
            for ln in lay.lines:
                if not ln.text:
                    continue
                bx, by = x + ln.x + dx, y + ln.baseline + dy
                if ls == 0 and ln.gap == 0:
                    tw.append((bx, by), ln.text, font=font, fontsize=size)
                else:
                    cx = bx
                    for ch in ln.text:
                        if ch != " ":
                            tw.append((cx, by), ch, font=font, fontsize=size)
                        cx += m.char_adv(ch) * size + ls + (ln.gap if ch == " " else 0)
            tw.write_text(p, color=color, opacity=op, morph=morph)

        shadow = el.get("shadow")
        if shadow and shadow.get("color"):
            write(float(shadow.get("dx", 2)), float(shadow.get("dy", 2)), hex_to_rgb(shadow["color"]),
                  opacity * float(shadow.get("opacity", 0.5)))
        color = hex_to_rgb(el.get("color") or "#000000") or (0, 0, 0)
        write(0, 0, color, opacity)
        stroke = hex_to_rgb(el.get("strokeColor")) if el.get("strokeColor") and float(el.get("strokeWidth") or 0) > 0 else None
        if stroke:
            fname = "F" + fid[:12]
            try:
                p.insert_font(fontname=fname, fontbuffer=fonts.font_buffer(fid))
            except Exception:
                pass
            for ln in lay.lines:
                if not ln.text:
                    continue
                if ls == 0 and ln.gap == 0:
                    p.insert_text((x + ln.x, y + ln.baseline), ln.text, fontsize=size, fontname=fname, color=stroke,
                                  render_mode=1, border_width=float(el["strokeWidth"]) / max(size, 1), morph=morph,
                                  stroke_opacity=opacity)
                else:
                    cx = x + ln.x
                    for ch in ln.text:
                        if ch != " ":
                            p.insert_text((cx, y + ln.baseline), ch, fontsize=size, fontname=fname, color=stroke,
                                          render_mode=1, border_width=float(el["strokeWidth"]) / max(size, 1),
                                          morph=morph, stroke_opacity=opacity)
                        cx += m.char_adv(ch) * size + ls + (ln.gap if ch == " " else 0)
        if el.get("underline"):
            sh = p.new_shape()
            for ln in lay.lines:
                if not ln.text.strip():
                    continue
                uy = y + ln.baseline + size * 0.12
                extra = ln.gap * ln.text.count(" ")
                sh.draw_line((x + ln.x, uy), (x + ln.x + ln.width + extra, uy))
            sh.finish(width=max(0.5, size * 0.06), color=color, stroke_opacity=opacity, morph=morph)
            sh.commit()

    # image ---------------------------------------------------------------
    def image_bytes(self, el: dict) -> tuple[bytes, bool]:
        crop = el.get("crop")
        key = (el.get("assetId"), bool(el.get("flipX")), bool(el.get("flipY")), round(float(el.get("opacity", 1) or 1), 3),
               tuple(round(v, 4) for v in (crop or {}).values()) if crop else None, el.get("maxDpi"))
        if key in self._img_cache:
            return self._img_cache[key], True
        path = self.asset_path(el.get("assetId"))
        raw = path.read_bytes()
        opacity = float(el.get("opacity", 1) if el.get("opacity") is not None else 1)
        if not crop and not el.get("flipX") and not el.get("flipY") and opacity >= 0.999 and not el.get("maxDpi"):
            self._img_cache[key] = raw
            return raw, False
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(raw))
        im.load()
        if crop:
            W, H = im.size
            cx, cy = float(crop.get("x", 0)), float(crop.get("y", 0))
            cw, ch = float(crop.get("width", 1)), float(crop.get("height", 1))
            box = (int(cx * W), int(cy * H), max(int(cx * W) + 1, int((cx + cw) * W)), max(int(cy * H) + 1, int((cy + ch) * H)))
            im = im.crop(box)
        if el.get("flipX"):
            im = ImageOps.mirror(im)
        if el.get("flipY"):
            im = ImageOps.flip(im)
        maxdpi = el.get("maxDpi")
        if maxdpi:
            target_w = int(float(el["width"]) / 72 * float(maxdpi))
            if im.width > target_w > 0:
                im = im.resize((target_w, max(1, int(im.height * target_w / im.width))), Image.LANCZOS)
        fmt = "PNG"
        if opacity < 0.999:
            im = im.convert("RGBA")
            a = im.getchannel("A").point(lambda v: int(v * opacity))
            im.putalpha(a)
        elif im.mode in ("RGB", "L") and path.suffix.lower() in (".jpg", ".jpeg"):
            fmt = "JPEG"
        buf = io.BytesIO()
        if fmt == "JPEG":
            im.save(buf, "JPEG", quality=92)
        else:
            if im.mode not in ("RGB", "RGBA", "L", "LA"):
                im = im.convert("RGBA")
            im.save(buf, "PNG", optimize=False)
        data = buf.getvalue()
        self._img_cache[key] = data
        return data, False

    def draw_image(self, p: fitz.Page, el: dict) -> None:
        data, _ = self.image_bytes(el)
        x, y, w, h = float(el["x"]), float(el["y"]), float(el["width"]), float(el["height"])
        if w <= 0 or h <= 0:
            return
        rot = float(el.get("rotation") or 0)
        if abs(rot) < 1e-6:
            key = (id(p.parent), id(data))
            xref = self._img_xrefs.get(key, 0)
            if xref:
                p.insert_image(fitz.Rect(x, y, x + w, y + h), xref=xref, keep_proportion=False, overlay=True)
            else:
                xref = p.insert_image(fitz.Rect(x, y, x + w, y + h), stream=data, keep_proportion=False, overlay=True)
                self._img_xrefs[key] = xref
            return
        tmp = fitz.open()
        tp = tmp.new_page(width=w, height=h)
        tp.insert_image(tp.rect, stream=data, keep_proportion=False)
        aabb = _rot_aabb(x, y, w, h, rot)
        p.show_pdf_page(aabb, tmp, 0, keep_proportion=True, rotate=-rot)

    # shapes ---------------------------------------------------------------
    def draw_shape(self, p: fitz.Page, el: dict) -> None:
        t = el["type"]
        x, y, w, h = float(el["x"]), float(el["y"]), float(el["width"]), float(el["height"])
        op = float(el.get("opacity", 1) if el.get("opacity") is not None else 1)
        fill = hex_to_rgb(el.get("fill")) if el.get("fill") else None
        stroke = hex_to_rgb(el.get("stroke")) if el.get("stroke") else None
        sw = float(el.get("strokeWidth") or 0)
        if sw <= 0:
            stroke = None
        morph = _morph(el)
        sh = p.new_shape()
        close = True
        if t == "rect":
            r = float(el.get("cornerRadius") or 0)
            if r > 0:
                r = min(r, w / 2, h / 2)
                k = 0.5523 * r
                sh.draw_line((x + r, y), (x + w - r, y))
                sh.draw_bezier((x + w - r, y), (x + w - r + k, y), (x + w, y + r - k), (x + w, y + r))
                sh.draw_line((x + w, y + r), (x + w, y + h - r))
                sh.draw_bezier((x + w, y + h - r), (x + w, y + h - r + k), (x + w - r + k, y + h), (x + w - r, y + h))
                sh.draw_line((x + w - r, y + h), (x + r, y + h))
                sh.draw_bezier((x + r, y + h), (x + r - k, y + h), (x, y + h - r + k), (x, y + h - r))
                sh.draw_line((x, y + h - r), (x, y + r))
                sh.draw_bezier((x, y + r), (x, y + r - k), (x + r - k, y), (x + r, y))
            else:
                sh.draw_rect(fitz.Rect(x, y, x + w, y + h))
        elif t == "ellipse":
            sh.draw_oval(fitz.Rect(x, y, x + w, y + h))
        elif t in ("line", "arrow"):
            pts = el.get("points") or [0, h / 2, w, h / 2]
            p1 = fitz.Point(x + pts[0], y + pts[1])
            p2 = fitz.Point(x + pts[2], y + pts[3])
            stroke = stroke or (0, 0, 0)
            sw = sw or 1
            if t == "arrow":
                L = max(1e-6, math.hypot(p2.x - p1.x, p2.y - p1.y))
                ux, uy = (p2.x - p1.x) / L, (p2.y - p1.y) / L
                hl = float(el.get("headSize") or max(6, sw * 4))
                base = fitz.Point(p2.x - ux * hl, p2.y - uy * hl)
                sh.draw_line(p1, base)
                sh.finish(width=sw, color=stroke, fill=None, stroke_opacity=op, morph=morph, closePath=False, dashes=_dashes(el), lineCap=1)
                left = fitz.Point(base.x - uy * hl * 0.5, base.y + ux * hl * 0.5)
                right = fitz.Point(base.x + uy * hl * 0.5, base.y - ux * hl * 0.5)
                sh.draw_polyline([p2, left, right, p2])
                sh.finish(width=0, color=None, fill=stroke, fill_opacity=op, morph=morph, closePath=True)
                sh.commit()
                return
            sh.draw_line(p1, p2)
            close = False
            fill = None
        elif t == "polygon":
            pts = el.get("points") or []
            if len(pts) >= 6:
                ptl = [fitz.Point(x + pts[i], y + pts[i + 1]) for i in range(0, len(pts) - 1, 2)]
                sh.draw_polyline(ptl + [ptl[0]])
        sh.finish(width=sw, color=stroke, fill=fill, fill_opacity=op, stroke_opacity=op, morph=morph,
                  closePath=close, dashes=_dashes(el), lineCap=1 if t in ("line",) else 0)
        sh.commit()

    def draw_vector(self, p: fitz.Page, el: dict) -> None:
        x, y = float(el["x"]), float(el["y"])
        nw, nh = float(el.get("natWidth") or el["width"]), float(el.get("natHeight") or el["height"])
        sx = float(el["width"]) / nw if nw else 1
        sy = float(el["height"]) / nh if nh else 1
        if el.get("flipX"):
            sx = -sx
        if el.get("flipY"):
            sy = -sy
        ox = x + (float(el["width"]) if el.get("flipX") else 0)
        oy = y + (float(el["height"]) if el.get("flipY") else 0)
        op = float(el.get("opacity", 1) if el.get("opacity") is not None else 1)
        morph = _morph(el)
        sh = p.new_shape()
        sscale = (abs(sx) + abs(sy)) / 2
        for vp in el.get("paths") or []:
            cmds = parse_svg_path(vp.get("d", ""))
            cur = None
            start = None
            drew = False
            for c in cmds:
                if c[0] == "M":
                    cur = fitz.Point(ox + c[1] * sx, oy + c[2] * sy)
                    start = cur
                elif c[0] == "L" and cur is not None:
                    nxt = fitz.Point(ox + c[1] * sx, oy + c[2] * sy)
                    sh.draw_line(cur, nxt)
                    cur = nxt
                    drew = True
                elif c[0] == "C" and cur is not None:
                    c1 = fitz.Point(ox + c[1] * sx, oy + c[2] * sy)
                    c2 = fitz.Point(ox + c[3] * sx, oy + c[4] * sy)
                    nxt = fitz.Point(ox + c[5] * sx, oy + c[6] * sy)
                    sh.draw_bezier(cur, c1, c2, nxt)
                    cur = nxt
                    drew = True
                elif c[0] == "Z" and cur is not None and start is not None:
                    if abs(cur.x - start.x) > 1e-3 or abs(cur.y - start.y) > 1e-3:
                        sh.draw_line(cur, start)
                    cur = start
            if not drew:
                continue
            fill = hex_to_rgb(vp.get("fill")) if vp.get("fill") else None
            stroke = hex_to_rgb(vp.get("stroke")) if vp.get("stroke") and float(vp.get("strokeWidth") or 0) > 0 else None
            sh.finish(width=float(vp.get("strokeWidth") or 0) * sscale if stroke else 0, color=stroke, fill=fill,
                      fill_opacity=op * float(vp.get("fillOpacity", 1) if vp.get("fillOpacity") is not None else 1),
                      stroke_opacity=op * float(vp.get("strokeOpacity", 1) if vp.get("strokeOpacity") is not None else 1),
                      even_odd=bool(vp.get("evenOdd")), closePath=False, morph=morph,
                      lineCap=int(vp.get("lineCap") or 0), lineJoin=int(vp.get("lineJoin") or 0))
        sh.commit()

    # codes ----------------------------------------------------------------
    def draw_qr(self, p: fitz.Page, el: dict, content: str) -> None:
        if not content:
            return
        mat = codes.qr_matrix(content, el.get("ecc") or "M", int(el.get("margin", 2) if el.get("margin") is not None else 2))
        n = len(mat)
        x, y, w, h = float(el["x"]), float(el["y"]), float(el["width"]), float(el["height"])
        size = min(w, h)
        mod = size / n
        ox, oy = x + (w - size) / 2, y + (h - size) / 2
        morph = _morph(el)
        op = float(el.get("opacity", 1) if el.get("opacity") is not None else 1)
        bg = hex_to_rgb(el.get("bg")) if el.get("bg") else None
        if bg:
            sh = p.new_shape()
            sh.draw_rect(fitz.Rect(ox, oy, ox + size, oy + size))
            sh.finish(width=0, color=None, fill=bg, fill_opacity=op, morph=morph)
            sh.commit()
        sh = p.new_shape()
        for r, row in enumerate(mat):
            c = 0
            while c < n:
                if row[c]:
                    s = c
                    while c < n and row[c]:
                        c += 1
                    sh.draw_rect(fitz.Rect(ox + s * mod, oy + r * mod, ox + c * mod + 0.01, oy + (r + 1) * mod + 0.01))
                else:
                    c += 1
        sh.finish(width=0, color=None, fill=hex_to_rgb(el.get("fg") or "#000000"), fill_opacity=op, morph=morph)
        sh.commit()

    def draw_barcode(self, p: fitz.Page, el: dict, content: str) -> None:
        if not content:
            return
        data = codes.code128_bars(content)
        x, y, w, h = float(el["x"]), float(el["y"]), float(el["width"]), float(el["height"])
        morph = _morph(el)
        op = float(el.get("opacity", 1) if el.get("opacity") is not None else 1)
        show_text = el.get("showText", True)
        text_h = min(h * 0.28, 14) if show_text else 0
        bar_h = h - text_h
        mod = w / data["total"]
        bg = hex_to_rgb(el.get("bg")) if el.get("bg") else None
        if bg:
            sh = p.new_shape()
            sh.draw_rect(fitz.Rect(x, y, x + w, y + h))
            sh.finish(width=0, color=None, fill=bg, fill_opacity=op, morph=morph)
            sh.commit()
        sh = p.new_shape()
        for bx, bw in data["bars"]:
            sh.draw_rect(fitz.Rect(x + bx * mod, y, x + (bx + bw) * mod, y + bar_h))
        fg = hex_to_rgb(el.get("fg") or "#000000")
        sh.finish(width=0, color=None, fill=fg, fill_opacity=op, morph=morph)
        sh.commit()
        if show_text:
            self.draw_text(p, {"x": x, "y": y + bar_h, "width": w, "height": text_h, "fontFamily": fonts.DEFAULT_FAMILY,
                               "fontSize": text_h * 0.8, "align": "center", "vAlign": "middle", "wrap": False,
                               "color": el.get("fg") or "#000000", "lineHeight": 1.0, "opacity": op,
                               "rotation": el.get("rotation", 0), "_pivot": (x, y)}, content)
