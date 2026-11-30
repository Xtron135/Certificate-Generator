import { useEffect, useMemo, useState } from 'react'
import { Arrow, Ellipse, Group, Image as KImage, Line, Path, Rect, Shape } from 'react-konva'
import type { Element } from '../types'
import { cssFamily, getMeasurer, onFontsChanged, resolveFont } from '../lib/fonts'
import { layoutText, type Layout } from '../lib/textLayout'
import { api } from '../api'

export function useFontsVersion() {
  const [v, setV] = useState(0)
  useEffect(() => { const off = onFontsChanged(() => setV((x) => x + 1)); return () => { off() } }, [])
  return v
}

const imgCache = new Map<string, HTMLImageElement>()
export function useImage(url: string | null) {
  const [img, setImg] = useState<HTMLImageElement | null>(url ? imgCache.get(url) || null : null)
  useEffect(() => {
    if (!url) { setImg(null); return }
    const c = imgCache.get(url)
    if (c && c.complete) { setImg(c); return }
    const i = c || new window.Image()
    if (!c) { i.src = url; imgCache.set(url, i) }
    const done = () => setImg(i)
    i.addEventListener('load', done)
    return () => i.removeEventListener('load', done)
  }, [url])
  return img
}

const codeCache = new Map<string, any>()
const codePending = new Map<string, Promise<any>>()
function useCode(kind: 'qr' | 'barcode', text: string, ecc = 'M', margin = 2) {
  const key = `${kind}|${text}|${ecc}|${margin}`
  const [data, setData] = useState<any>(codeCache.get(key) || null)
  useEffect(() => {
    if (codeCache.has(key)) { setData(codeCache.get(key)); return }
    if (!text) { setData(null); return }
    let alive = true
    let p = codePending.get(key)
    if (!p) {
      p = api.get(kind === 'qr' ? `/api/codes/qr?text=${encodeURIComponent(text)}&ecc=${ecc}&margin=${margin}` : `/api/codes/barcode?text=${encodeURIComponent(text)}`)
      codePending.set(key, p)
    }
    p.then((d) => { codeCache.set(key, d); if (alive) setData(d) }).catch(() => {})
    return () => { alive = false }
  }, [key])
  return data
}

export function computeLayout(el: Element, text: string): { layout: Layout | null; fid: string | null } {
  const { id } = resolveFont(el.fontFamily, !!el.bold, !!el.italic)
  const m = getMeasurer(id)
  if (!m) return { layout: null, fid: id }
  return { layout: layoutText(el as any, text, m), fid: id }
}

const NON_LATIN = /[^\u0000-ɏ -⁯€™]/

export function TextNode({ el, text, showOverflow }: { el: Element; text: string; showOverflow: boolean }) {
  useFontsVersion()
  const { layout, fid } = computeLayout(el, text)
  const ls = el.letterSpacing || 0
  return (
    <Shape
      width={el.width}
      height={el.height}
      opacity={el.opacity ?? 1}
      perfectDrawEnabled={false}
      sceneFunc={(kctx) => {
        const ctx = (kctx as any)._context as CanvasRenderingContext2D
        if (el.bgColor) { ctx.fillStyle = el.bgColor; ctx.fillRect(0, 0, el.width, el.height) }
        if (!layout || !fid) return
        const m = getMeasurer(fid)!
        ctx.font = `${layout.fontSize}px ${cssFamily(fid)}`
        try { (ctx as any).fontKerning = 'none' } catch { /* older browsers */ }
        ctx.textBaseline = 'alphabetic'
        const drawPass = (dx: number, dy: number, fill: string, alpha: number) => {
          ctx.save()
          ctx.globalAlpha *= alpha
          ctx.fillStyle = fill
          for (const ln of layout.lines) {
            if (!ln.text) continue
            if (NON_LATIN.test(ln.text) && !ls && !ln.gap) { ctx.fillText(ln.text, ln.x + dx, ln.baseline + dy); continue }
            let cx = ln.x + dx
            for (const ch of ln.text) {
              if (ch !== ' ') ctx.fillText(ch, cx, ln.baseline + dy)
              cx += m.charAdv(ch) * layout.fontSize + ls + (ch === ' ' ? ln.gap : 0)
            }
          }
          ctx.restore()
        }
        if (el.shadow?.color) drawPass(el.shadow.dx ?? 2, el.shadow.dy ?? 2, el.shadow.color, el.shadow.opacity ?? 0.5)
        drawPass(0, 0, el.color || '#000000', 1)
        if (el.strokeColor && (el.strokeWidth || 0) > 0) {
          ctx.save()
          ctx.strokeStyle = el.strokeColor
          ctx.lineWidth = el.strokeWidth || 1
          for (const ln of layout.lines) {
            let cx = ln.x
            for (const ch of ln.text) {
              if (ch !== ' ') ctx.strokeText(ch, cx, ln.baseline)
              cx += m.charAdv(ch) * layout.fontSize + ls + (ch === ' ' ? ln.gap : 0)
            }
          }
          ctx.restore()
        }
        if (el.underline) {
          ctx.save()
          ctx.strokeStyle = el.color || '#000'
          ctx.lineWidth = Math.max(0.5, layout.fontSize * 0.06)
          for (const ln of layout.lines) {
            if (!ln.text.trim()) continue
            const uy = ln.baseline + layout.fontSize * 0.12
            ctx.beginPath(); ctx.moveTo(ln.x, uy); ctx.lineTo(ln.x + ln.width + ln.gap * (ln.text.split(' ').length - 1), uy); ctx.stroke()
          }
          ctx.restore()
        }
        if (showOverflow && layout.overflow && text.trim()) {
          ctx.save()
          ctx.setLineDash([4, 3])
          ctx.strokeStyle = '#e03131'
          ctx.lineWidth = 1
          ctx.strokeRect(0, 0, el.width, el.height)
          ctx.restore()
        }
      }}
      hitFunc={(kctx, shape) => { kctx.beginPath(); kctx.rect(0, 0, el.width, el.height); kctx.closePath(); kctx.fillStrokeShape(shape) }}
    />
  )
}

export function ImageNode({ el, projectId }: { el: Element; projectId: string }) {
  const img = useImage(el.assetId ? `/api/projects/${projectId}/assets/${el.assetId}` : null)
  if (!img) return <Rect width={el.width} height={el.height} fill="#e5e7eb" stroke="#9ca3af" dash={[4, 4]} />
  const c = el.crop
  const crop = c ? { x: c.x * img.naturalWidth, y: c.y * img.naturalHeight, width: c.width * img.naturalWidth, height: c.height * img.naturalHeight } : undefined
  return (
    <KImage image={img} width={el.width} height={el.height} crop={crop} opacity={el.opacity ?? 1}
      scaleX={el.flipX ? -1 : 1} scaleY={el.flipY ? -1 : 1} x={el.flipX ? el.width : 0} y={el.flipY ? el.height : 0} />
  )
}

export function QRNode({ el, text }: { el: Element; text: string }) {
  const data = useCode('qr', text, el.ecc || 'M', el.margin ?? 2)
  const size = Math.min(el.width, el.height)
  return (
    <Shape width={el.width} height={el.height} opacity={el.opacity ?? 1}
      sceneFunc={(kctx) => {
        const ctx = (kctx as any)._context as CanvasRenderingContext2D
        const ox = (el.width - size) / 2, oy = (el.height - size) / 2
        if (el.bg) { ctx.fillStyle = el.bg; ctx.fillRect(ox, oy, size, size) }
        if (!data) { ctx.strokeStyle = '#999'; ctx.strokeRect(ox, oy, size, size); return }
        const n = data.matrix.length
        const mod = size / n
        ctx.fillStyle = el.fg || '#000'
        data.matrix.forEach((row: number[], r: number) => row.forEach((v, c) => { if (v) ctx.fillRect(ox + c * mod, oy + r * mod, mod + 0.02, mod + 0.02) }))
      }}
      hitFunc={(kctx, shape) => { kctx.beginPath(); kctx.rect(0, 0, el.width, el.height); kctx.closePath(); kctx.fillStrokeShape(shape) }} />
  )
}

export function BarcodeNode({ el, text }: { el: Element; text: string }) {
  const data = useCode('barcode', text)
  return (
    <Shape width={el.width} height={el.height} opacity={el.opacity ?? 1}
      sceneFunc={(kctx) => {
        const ctx = (kctx as any)._context as CanvasRenderingContext2D
        if (el.bg) { ctx.fillStyle = el.bg; ctx.fillRect(0, 0, el.width, el.height) }
        if (!data) return
        const textH = el.showText !== false ? Math.min(el.height * 0.28, 14) : 0
        const mod = el.width / data.total
        ctx.fillStyle = el.fg || '#000'
        for (const [x, w] of data.bars) ctx.fillRect(x * mod, 0, w * mod, el.height - textH)
        if (textH) {
          ctx.font = `${textH * 0.8}px sans-serif`
          ctx.textAlign = 'center'
          ctx.textBaseline = 'middle'
          ctx.fillText(text, el.width / 2, el.height - textH / 2)
        }
      }}
      hitFunc={(kctx, shape) => { kctx.beginPath(); kctx.rect(0, 0, el.width, el.height); kctx.closePath(); kctx.fillStrokeShape(shape) }} />
  )
}

const CAP = ['butt', 'round', 'square'] as const
const JOIN = ['miter', 'round', 'bevel'] as const

export function VectorNode({ el }: { el: Element }) {
  const sx = el.natWidth ? el.width / el.natWidth : 1
  const sy = el.natHeight ? el.height / el.natHeight : 1
  const paths = el.paths || []
  return (
    <Group opacity={el.opacity ?? 1} scaleX={sx * (el.flipX ? -1 : 1)} scaleY={sy * (el.flipY ? -1 : 1)} x={el.flipX ? el.width : 0} y={el.flipY ? el.height : 0}>
      {paths.length === 0 && <Rect width={el.natWidth || el.width} height={el.natHeight || el.height} stroke="#9ca3af" dash={[4, 4]} />}
      {paths.map((p, i) => (
        <Path key={i} data={p.d} fill={p.fill || undefined} stroke={p.stroke || undefined} strokeWidth={p.strokeWidth || 0}
          fillEnabled={!!p.fill} strokeEnabled={!!p.stroke && p.strokeWidth > 0}
          lineCap={CAP[p.lineCap] || 'butt'} lineJoin={JOIN[p.lineJoin] || 'miter'}
          {...({ fillRule: p.evenOdd ? 'evenodd' : 'nonzero' } as any)}
          opacity={p.fill ? p.fillOpacity ?? 1 : p.strokeOpacity ?? 1} perfectDrawEnabled={false} />
      ))}
      <Rect width={el.natWidth || el.width} height={el.natHeight || el.height} fill="transparent" />
    </Group>
  )
}

export function ShapeNode({ el }: { el: Element }) {
  const common = { opacity: el.opacity ?? 1, dash: el.dash || undefined }
  const fill = el.fill || undefined
  const stroke = el.stroke || undefined
  const sw = el.strokeWidth || 0
  switch (el.type) {
    case 'rect': return <Rect width={el.width} height={el.height} cornerRadius={el.cornerRadius || 0} fill={fill} stroke={stroke} strokeWidth={sw} strokeEnabled={sw > 0} {...common} />
    case 'ellipse': return <Ellipse x={el.width / 2} y={el.height / 2} radiusX={el.width / 2} radiusY={el.height / 2} fill={fill} stroke={stroke} strokeWidth={sw} strokeEnabled={sw > 0} {...common} />
    case 'line': return <><Rect width={el.width} height={el.height} fill="transparent" /><Line points={el.points || [0, el.height / 2, el.width, el.height / 2]} stroke={stroke || '#000'} strokeWidth={sw || 1} lineCap="round" hitStrokeWidth={12} {...common} /></>
    case 'arrow': return <><Rect width={el.width} height={el.height} fill="transparent" /><Arrow points={el.points || [0, el.height / 2, el.width, el.height / 2]} stroke={stroke || '#000'} fill={stroke || '#000'} strokeWidth={sw || 1} pointerLength={el.headSize || 10} pointerWidth={el.headSize || 10} hitStrokeWidth={12} {...common} /></>
    case 'polygon': return <Line points={el.points || []} closed fill={fill} stroke={stroke} strokeWidth={sw} strokeEnabled={sw > 0} {...common} />
    default: return null
  }
}

export function useMemoText(el: Element, ctx: Record<string, string>, showTokens: boolean, subst: (t: string | undefined, c: Record<string, string>) => string) {
  return useMemo(() => (showTokens ? el.text || '' : subst(el.text, ctx)), [el.text, ctx, showTokens])
}
