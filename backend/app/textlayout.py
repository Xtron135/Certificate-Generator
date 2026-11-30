"""Deterministic text layout shared (by algorithm) with the browser editor.

The TypeScript twin lives in ``frontend/src/lib/textLayout.ts``. Both use the same advance
width table (from :func:`fonts.font_metrics`) so line breaks, auto-fit sizes and positions match.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


class Measurer:
    def __init__(self, metrics: dict[str, Any], fallback=None):
        self.adv: dict[str, float] = metrics["advances"]
        self.missing = metrics.get("missingAdvance", 0.5)
        self.ascender = metrics["ascender"]
        self.descender = metrics["descender"]
        self.fallback = fallback  # callable(ch) -> advance in em, for chars outside the table

    def char_adv(self, ch: str) -> float:
        a = self.adv.get(str(ord(ch)))
        if a is None:
            if self.fallback is not None:
                try:
                    return float(self.fallback(ch))
                except Exception:
                    return self.missing
            return self.missing
        return a

    def width(self, s: str, size: float, ls: float = 0.0) -> float:
        if not s:
            return 0.0
        total = 0.0
        for ch in s:
            total += self.char_adv(ch)
        return total * size + ls * (len(s) - 1)


@dataclass
class Line:
    text: str
    x: float
    baseline: float
    width: float
    gap: float = 0.0          # extra space added at each ' ' (justify)


@dataclass
class Layout:
    font_size: float
    line_height: float
    lines: list[Line] = field(default_factory=list)
    overflow: bool = False
    content_width: float = 0.0
    content_height: float = 0.0


def _break_word(word: str, m: Measurer, size: float, ls: float, maxw: float) -> list[str]:
    parts: list[str] = []
    cur = ""
    for ch in word:
        cand = cur + ch
        if cur and m.width(cand, size, ls) > maxw + 0.01:
            parts.append(cur)
            cur = ch
        else:
            cur = cand
    parts.append(cur)
    return parts


def wrap_paragraph(p: str, m: Measurer, size: float, ls: float, maxw: float) -> list[str]:
    words = p.split(" ")
    lines: list[str] = []
    cur: str | None = None
    for w in words:
        if cur is None:
            if m.width(w, size, ls) > maxw + 0.01 and len(w) > 1:
                pieces = _break_word(w, m, size, ls, maxw)
                lines.extend(pieces[:-1])
                cur = pieces[-1]
            else:
                cur = w
            continue
        cand = cur + " " + w
        if m.width(cand, size, ls) <= maxw + 0.01:
            cur = cand
        else:
            lines.append(cur)
            if m.width(w, size, ls) > maxw + 0.01 and len(w) > 1:
                pieces = _break_word(w, m, size, ls, maxw)
                lines.extend(pieces[:-1])
                cur = pieces[-1]
            else:
                cur = w
    lines.append(cur if cur is not None else "")
    return lines


def layout_text(el: dict[str, Any], text: str, m: Measurer) -> Layout:
    W = float(el.get("width") or 0)
    H = float(el.get("height") or 0)
    size = float(el.get("fontSize") or 12)
    lh_mult = float(el.get("lineHeight") or 1.2)
    ls = float(el.get("letterSpacing") or 0)
    wrap = bool(el.get("wrap", True))
    align = el.get("align") or "left"
    valign = el.get("vAlign") or "top"
    paragraphs = text.split("\n")

    def build(sz: float):
        lines: list[str] = []
        last_flags: list[bool] = []
        for para in paragraphs:
            pl = wrap_paragraph(para, m, sz, ls, W) if wrap else [para]
            lines.extend(pl)
            last_flags.extend([False] * (len(pl) - 1) + [True])
        widths = [m.width(l, sz, ls) for l in lines]
        return lines, widths, last_flags

    def fits(lines, widths, sz):
        return (max(widths) if widths else 0) <= W + 0.01 and len(lines) * sz * lh_mult <= H + 0.01

    lines, widths, last_flags = build(size)
    if el.get("autoFit") and not fits(lines, widths, size):
        min_size = float(el.get("minFontSize") or 6)
        lo, hi = min_size, size
        for _ in range(18):
            mid = (lo + hi) / 2
            l2, w2, _f = build(mid)
            if fits(l2, w2, mid):
                lo = mid
            else:
                hi = mid
        size = math.floor(lo * 10 + 1e-9) / 10
        lines, widths, last_flags = build(size)

    line_h = size * lh_mult
    total = line_h * len(lines)
    top = 0.0 if valign == "top" else (H - total) / 2 if valign == "middle" else H - total
    glyph_h = (m.ascender - m.descender) * size
    out = Layout(font_size=size, line_height=line_h)
    for i, (t, w) in enumerate(zip(lines, widths)):
        baseline = top + i * line_h + (line_h - glyph_h) / 2 + m.ascender * size
        gap = 0.0
        if align == "center":
            x = (W - w) / 2
        elif align == "right":
            x = W - w
        else:
            x = 0.0
            if align == "justify" and not last_flags[i]:
                spaces = t.count(" ")
                if spaces > 0 and w < W:
                    gap = (W - w) / spaces
        out.lines.append(Line(text=t, x=x, baseline=baseline, width=w, gap=gap))
    out.content_width = max(widths) if widths else 0.0
    out.content_height = total
    # Wrapped, top-aligned text without auto-fit simply flows onto more lines below the box.
    flows_down = wrap and valign == "top" and not el.get("autoFit")
    out.overflow = out.content_width > W + 0.5 or (total > H + 0.5 and not flows_down)
    return out
