// Mirror of backend/app/textlayout.py — keep both in sync so editor == PDF.
export interface Metrics { id: string; ascender: number; descender: number; advances: Record<string, number>; missingAdvance: number }

export class Measurer {
  adv: Record<string, number>
  missing: number
  ascender: number
  descender: number
  fallback?: (ch: string) => number
  constructor(m: Metrics, fallback?: (ch: string) => number) {
    this.adv = m.advances
    this.missing = m.missingAdvance ?? 0.5
    this.ascender = m.ascender
    this.descender = m.descender
    this.fallback = fallback
  }
  charAdv(ch: string): number {
    const a = this.adv[String(ch.codePointAt(0))]
    if (a === undefined) {
      if (this.fallback) {
        try { return this.fallback(ch) } catch { return this.missing }
      }
      return this.missing
    }
    return a
  }
  width(s: string, size: number, ls = 0): number {
    if (!s) return 0
    let total = 0
    let n = 0
    for (const ch of s) { total += this.charAdv(ch); n++ }
    return total * size + ls * (n - 1)
  }
}

export interface Line { text: string; x: number; baseline: number; width: number; gap: number }
export interface Layout { fontSize: number; lineHeight: number; lines: Line[]; overflow: boolean; contentWidth: number; contentHeight: number }

export interface TextBox {
  width: number; height: number; fontSize?: number; lineHeight?: number; letterSpacing?: number
  wrap?: boolean; align?: string; vAlign?: string; autoFit?: boolean; minFontSize?: number
}

function breakWord(word: string, m: Measurer, size: number, ls: number, maxw: number): string[] {
  const parts: string[] = []
  let cur = ''
  for (const ch of word) {
    const cand = cur + ch
    if (cur && m.width(cand, size, ls) > maxw + 0.01) { parts.push(cur); cur = ch } else cur = cand
  }
  parts.push(cur)
  return parts
}

const clen = (s: string) => Array.from(s).length

export function wrapParagraph(p: string, m: Measurer, size: number, ls: number, maxw: number): string[] {
  const words = p.split(' ')
  const lines: string[] = []
  let cur: string | null = null
  for (const w of words) {
    if (cur === null) {
      if (m.width(w, size, ls) > maxw + 0.01 && clen(w) > 1) {
        const pieces = breakWord(w, m, size, ls, maxw)
        lines.push(...pieces.slice(0, -1)); cur = pieces[pieces.length - 1]
      } else cur = w
      continue
    }
    const cand: string = cur + ' ' + w
    if (m.width(cand, size, ls) <= maxw + 0.01) cur = cand
    else {
      lines.push(cur)
      if (m.width(w, size, ls) > maxw + 0.01 && clen(w) > 1) {
        const pieces = breakWord(w, m, size, ls, maxw)
        lines.push(...pieces.slice(0, -1)); cur = pieces[pieces.length - 1]
      } else cur = w
    }
  }
  lines.push(cur ?? '')
  return lines
}

export function layoutText(el: TextBox, text: string, m: Measurer): Layout {
  const W = Number(el.width || 0)
  const H = Number(el.height || 0)
  let size = Number(el.fontSize || 12)
  const lhMult = Number(el.lineHeight || 1.2)
  const ls = Number(el.letterSpacing || 0)
  const wrap = el.wrap ?? true
  const align = el.align || 'left'
  const valign = el.vAlign || 'top'
  const paragraphs = text.split('\n')

  const build = (sz: number) => {
    const lines: string[] = []
    const last: boolean[] = []
    for (const para of paragraphs) {
      const pl = wrap ? wrapParagraph(para, m, sz, ls, W) : [para]
      lines.push(...pl)
      for (let i = 0; i < pl.length; i++) last.push(i === pl.length - 1)
    }
    const widths = lines.map((l) => m.width(l, sz, ls))
    return { lines, widths, last }
  }
  const fits = (b: { lines: string[]; widths: number[] }, sz: number) =>
    (b.widths.length ? Math.max(...b.widths) : 0) <= W + 0.01 && b.lines.length * sz * lhMult <= H + 0.01

  let b = build(size)
  if (el.autoFit && !fits(b, size)) {
    const minSize = Number(el.minFontSize || 6)
    let lo = minSize, hi = size
    for (let i = 0; i < 18; i++) {
      const mid = (lo + hi) / 2
      if (fits(build(mid), mid)) lo = mid
      else hi = mid
    }
    size = Math.floor(lo * 10 + 1e-9) / 10
    b = build(size)
  }
  const lineH = size * lhMult
  const total = lineH * b.lines.length
  const top = valign === 'top' ? 0 : valign === 'middle' ? (H - total) / 2 : H - total
  const glyphH = (m.ascender - m.descender) * size
  const out: Layout = { fontSize: size, lineHeight: lineH, lines: [], overflow: false, contentWidth: 0, contentHeight: total }
  b.lines.forEach((t, i) => {
    const w = b.widths[i]
    const baseline = top + i * lineH + (lineH - glyphH) / 2 + m.ascender * size
    let x = 0
    let gap = 0
    if (align === 'center') x = (W - w) / 2
    else if (align === 'right') x = W - w
    else if (align === 'justify' && !b.last[i]) {
      const spaces = t.split(' ').length - 1
      if (spaces > 0 && w < W) gap = (W - w) / spaces
    }
    out.lines.push({ text: t, x, baseline, width: w, gap })
  })
  out.contentWidth = b.widths.length ? Math.max(...b.widths) : 0
  // Wrapped, top-aligned text without auto-fit simply flows onto more lines below the box.
  const flowsDown = wrap && valign === 'top' && !el.autoFit
  out.overflow = out.contentWidth > W + 0.5 || (total > H + 0.5 && !flowsDown)
  return out
}
