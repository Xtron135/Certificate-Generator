import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Group, Image as KImage, Layer, Line, Rect, Shape, Stage, Transformer } from 'react-konva'
import type Konva from 'konva'
import { effective, patchElements, useStore } from '../store'
import type { Element, Page, Project } from '../types'
import { BarcodeNode, ImageNode, QRNode, ShapeNode, TextNode, VectorNode, useImage } from './ElementNode'
import { addElement, makeShape, makeText } from './actions'
import { buildContext, TOKEN_RE, normKey } from '../lib/fields'

const PAD = 40

function editorSubstitute(text: string | undefined, ctx: Record<string, string>) {
  if (!text) return ''
  return text.replace(TOKEN_RE, (m, k: string) => { const v = ctx[normKey(k)]; return v ? v : m })
}

export interface CanvasApi { fit: () => void; zoomTo: (z: number) => void }

export function Canvas({ apiRef }: { apiRef: React.MutableRefObject<CanvasApi | null> }) {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const setUI = useStore((s) => s.setUI)
  const page: Page = project.template.pages[Math.min(ui.pageIndex, project.template.pages.length - 1)]
  const wrapRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<Konva.Stage>(null)
  const trRef = useRef<Konva.Transformer>(null)
  const [size, setSize] = useState({ w: 800, h: 600 })
  const [pan, setPan] = useState({ x: PAD, y: PAD })
  const [space, setSpace] = useState(false)
  const [guides, setGuides] = useState<{ v: number[]; h: number[] }>({ v: [], h: [] })
  const [marquee, setMarquee] = useState<null | { x0: number; y0: number; x1: number; y1: number }>(null)
  const [hover, setHover] = useState<string | null>(null)
  const zoom = ui.zoom
  useEffect(() => { (window as any).__csStage = stageRef.current }, [])
  const ruler = ui.showRulers ? 20 : 0

  // ---------------------------------------------------------------- size / fit
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    ro.observe(el)
    setSize({ w: el.clientWidth, h: el.clientHeight })
    return () => ro.disconnect()
  }, [])
  const fit = useCallback(() => {
    if (!page) return
    const w = size.w - ruler, h = size.h - ruler
    const z = Math.max(0.1, Math.min((w - PAD * 2) / page.width, (h - PAD * 2) / page.height))
    setUI({ zoom: Math.round(z * 1000) / 1000 })
    setPan({ x: ruler + (w - page.width * z) / 2, y: ruler + (h - page.height * z) / 2 })
  }, [size.w, size.h, page?.width, page?.height, ruler])
  const zoomTo = useCallback((z: number, center?: { x: number; y: number }) => {
    const nz = Math.max(0.1, Math.min(8, z))
    const c = center || { x: size.w / 2, y: size.h / 2 }
    const px = (c.x - pan.x) / zoom, py = (c.y - pan.y) / zoom
    setUI({ zoom: nz })
    setPan({ x: c.x - px * nz, y: c.y - py * nz })
  }, [pan, zoom, size])
  const userAdjusted = useRef(false)
  apiRef.current = { fit: () => { userAdjusted.current = false; fit() }, zoomTo: (z) => { userAdjusted.current = true; zoomTo(z) } }
  const fittedPage = useRef('')
  useEffect(() => {
    const key = `${page?.id}|${page?.width}|${page?.height}`
    if (fittedPage.current !== key) { fittedPage.current = key; userAdjusted.current = false }
    if (size.w > 100 && size.h > 100 && !userAdjusted.current) fit()
  }, [page?.id, page?.width, page?.height, size.w, size.h, ruler])

  useEffect(() => {
    const down = (e: KeyboardEvent) => { if (e.code === 'Space' && !(e.target as HTMLElement).matches('input,textarea,select')) { setSpace(true); e.preventDefault() } }
    const up = (e: KeyboardEvent) => { if (e.code === 'Space') setSpace(false) }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up) }
  }, [])

  // ---------------------------------------------------------------- data
  const participant = project.participants[ui.participantIndex] || null
  const ctx = useMemo(() => buildContext(project, participant, ui.participantIndex), [project.globals, participant, ui.participantIndex])
  const els = useMemo(() => page.elements.map((e) => effective(e, project, ui.participantIndex)), [page.elements, participant])
  const editable = (e: Element) => !e.origin || !!e.detached
  const selected = new Set(ui.selectedIds)

  const bgScale = Math.min(3, Math.max(1, Math.ceil(zoom * (window.devicePixelRatio || 1) * 2) / 2))
  const bgUrl = page.background.type === 'source'
    ? `/api/projects/${project.id}/background/${page.background.sourcePage}.png?scale=${bgScale}&removed=${[...page.background.removed].sort().join(',')}`
    : null
  const bgImg = useImage(bgUrl)
  const [lastBg, setLastBg] = useState<HTMLImageElement | null>(null)
  useEffect(() => { if (bgImg) setLastBg(bgImg) }, [bgImg])

  // ---------------------------------------------------------------- transformer
  useEffect(() => {
    const tr = trRef.current
    const stage = stageRef.current
    if (!tr || !stage) return
    const nodes = ui.selectedIds.map((id) => stage.findOne(`#n_${id}`)).filter(Boolean) as Konva.Node[]
    const lockedOrBg = ui.selectedIds.some((id) => { const e = els.find((x) => x.id === id); return !e || e.locked || !editable(e) })
    tr.nodes(lockedOrBg ? [] : nodes)
    tr.getLayer()?.batchDraw()
  }, [ui.selectedIds, els, ui.pageIndex])

  const select = (id: string, additive: boolean) => {
    const el = page.elements.find((e) => e.id === id)
    let ids = [id]
    if (el?.groupId) ids = page.elements.filter((e) => e.groupId === el.groupId).map((e) => e.id)
    if (additive) {
      const cur = new Set(ui.selectedIds)
      const all = ids.every((i) => cur.has(i))
      ids.forEach((i) => (all ? cur.delete(i) : cur.add(i)))
      setUI({ selectedIds: [...cur] })
    } else if (!ids.every((i) => selected.has(i)) || ids.length !== selected.size) setUI({ selectedIds: ids })
  }

  // ---------------------------------------------------------------- snapping
  const snapTargets = () => {
    const xs = [0, page.width / 2, page.width]
    const ys = [0, page.height / 2, page.height]
    for (const e of els) {
      if (selected.has(e.id) || !e.visible || e.rotation) continue
      if (e.origin && !e.detached && e.type === 'vector' && e.width > page.width * 0.9) continue
      xs.push(e.x, e.x + e.width / 2, e.x + e.width)
      ys.push(e.y, e.y + e.height / 2, e.y + e.height)
    }
    return { xs, ys }
  }
  const onDragMove = (e: Konva.KonvaEventObject<DragEvent>) => {
    if (!ui.snap) return
    const node = e.target
    const el = els.find((x) => `n_${x.id}` === node.id())
    if (!el || el.rotation) return
    const thr = 5 / zoom
    let { x, y } = node.position()
    const w = el.width, h = el.height
    const { xs, ys } = snapTargets()
    const gv: number[] = [], gh: number[] = []
    let bestX: number | null = null, bestDX = thr
    for (const [off] of [[0], [w / 2], [w]]) for (const t of xs) { const d = Math.abs(x + off - t); if (d < bestDX) { bestDX = d; bestX = t - off; gv.length = 0; gv.push(t) } }
    let bestY: number | null = null, bestDY = thr
    for (const [off] of [[0], [h / 2], [h]]) for (const t of ys) { const d = Math.abs(y + off - t); if (d < bestDY) { bestDY = d; bestY = t - off; gh.length = 0; gh.push(t) } }
    if (bestX !== null) x = bestX
    else if (ui.showGrid) x = Math.round(x / ui.gridSize) * ui.gridSize
    if (bestY !== null) y = bestY
    else if (ui.showGrid) y = Math.round(y / ui.gridSize) * ui.gridSize
    node.position({ x, y })
    setGuides({ v: gv, h: gh })
  }
  const onDragEnd = () => {
    setGuides({ v: [], h: [] })
    const stage = stageRef.current!
    const patches = ui.selectedIds.map((id) => {
      const n = stage.findOne(`#n_${id}`)
      return n ? { id, patch: { x: round(n.x()), y: round(n.y()) } } : null
    }).filter(Boolean) as { id: string; patch: Partial<Element> }[]
    if (patches.length) patchElements(patches)
  }
  const onTransformEnd = () => {
    const stage = stageRef.current!
    const patches: { id: string; patch: Partial<Element> }[] = []
    for (const id of ui.selectedIds) {
      const n = stage.findOne(`#n_${id}`)
      const el = els.find((x) => x.id === id)
      if (!n || !el) continue
      const sx = n.scaleX(), sy = n.scaleY()
      const patch: Partial<Element> = { x: round(n.x()), y: round(n.y()), rotation: round(n.rotation()), width: round(Math.max(2, el.width * sx)), height: round(Math.max(2, el.height * sy)) }
      if (el.points) patch.points = el.points.map((v, i) => round(v * (i % 2 === 0 ? sx : sy)))
      n.scaleX(1); n.scaleY(1)
      patches.push({ id, patch })
    }
    patchElements(patches)
  }

  // ---------------------------------------------------------------- stage events
  const toPage = (pt: { x: number; y: number }) => ({ x: (pt.x - pan.x) / zoom, y: (pt.y - pan.y) / zoom })
  const onWheel = (e: Konva.KonvaEventObject<WheelEvent>) => {
    e.evt.preventDefault()
    userAdjusted.current = true
    if (e.evt.ctrlKey || e.evt.metaKey) {
      const p = stageRef.current!.getPointerPosition()!
      zoomTo(zoom * (e.evt.deltaY > 0 ? 1 / 1.1 : 1.1), p)
    } else {
      setPan((p) => ({ x: p.x - (e.evt.shiftKey ? e.evt.deltaY : e.evt.deltaX), y: p.y - (e.evt.shiftKey ? 0 : e.evt.deltaY) }))
    }
  }
  const isBackground = (t: Konva.Node) => t === stageRef.current || t.name() === 'page-bg'
  const onMouseDown = (e: Konva.KonvaEventObject<MouseEvent>) => {
    if (space || ui.tool === 'hand' || e.evt.button === 1) return
    const pos = toPage(stageRef.current!.getPointerPosition()!)
    if (ui.tool !== 'select') {
      const t = ui.tool
      const el = t === 'text' ? makeText(pos.x, pos.y) : makeShape(t === 'roundrect' ? 'rect' : (t as any), pos.x, pos.y, t === 'roundrect')
      addElement(el)
      return
    }
    if (isBackground(e.target)) {
      if (!e.evt.shiftKey) setUI({ selectedIds: [] })
      setMarquee({ x0: pos.x, y0: pos.y, x1: pos.x, y1: pos.y })
    }
  }
  const onMouseMove = () => {
    if (!marquee) return
    const pos = toPage(stageRef.current!.getPointerPosition()!)
    setMarquee({ ...marquee, x1: pos.x, y1: pos.y })
  }
  const onMouseUp = () => {
    if (!marquee) return
    const x0 = Math.min(marquee.x0, marquee.x1), x1 = Math.max(marquee.x0, marquee.x1)
    const y0 = Math.min(marquee.y0, marquee.y1), y1 = Math.max(marquee.y0, marquee.y1)
    setMarquee(null)
    if (x1 - x0 < 3 && y1 - y0 < 3) return
    const hit = els.filter((e) => e.visible && editable(e) && !e.locked && e.x < x1 && e.x + e.width > x0 && e.y < y1 && e.y + e.height > y0).map((e) => e.id)
    setUI({ selectedIds: hit })
  }

  const overridden = new Set(Object.keys(participant?.overrides || {}))
  const draggablePan = space || ui.tool === 'hand'

  return (
    <div ref={wrapRef} className="canvas-area" style={{ cursor: draggablePan ? 'grab' : ui.tool !== 'select' ? 'crosshair' : 'default' }}>
      {ui.showRulers && <Rulers pan={pan} zoom={zoom} w={size.w} h={size.h} />}
      <Stage ref={stageRef} width={size.w} height={size.h} onWheel={onWheel} onMouseDown={onMouseDown} onMouseMove={onMouseMove} onMouseUp={onMouseUp}
        draggable={draggablePan} x={draggablePan ? undefined : 0} y={draggablePan ? undefined : 0}
        onDragEnd={(e) => { if (e.target === stageRef.current) { userAdjusted.current = true; const s = stageRef.current!; setPan((p) => ({ x: p.x + s.x(), y: p.y + s.y() })); s.position({ x: 0, y: 0 }) } }}>
        <Layer>
          <Group x={pan.x} y={pan.y} scaleX={zoom} scaleY={zoom}>
            <Rect name="page-bg" width={page.width} height={page.height} fill={page.background.type === 'color' ? page.background.color : '#ffffff'} shadowColor="black" shadowBlur={12} shadowOpacity={0.18} />
            {page.background.type === 'source' && (bgImg || lastBg) && <KImage name="page-bg" image={(bgImg || lastBg)!} width={page.width} height={page.height} />}
            {ui.showGrid && <Grid w={page.width} h={page.height} step={ui.gridSize} zoom={zoom} />}
            {page.pageMode === 'blank' ? null : els.map((el) => {
              if (!el.visible) return null
              if (!editable(el)) {
                const show = ui.showDetected || hover === el.id || selected.has(el.id)
                return (
                  <Rect key={el.id} id={`n_${el.id}`} x={el.x} y={el.y} width={el.width} height={el.height} rotation={el.rotation}
                    stroke={selected.has(el.id) ? '#2753d8' : '#2753d8'} strokeWidth={(selected.has(el.id) ? 2 : 1) / zoom} dash={[4 / zoom, 3 / zoom]}
                    strokeEnabled={show} opacity={selected.has(el.id) ? 1 : hover === el.id ? 0.9 : 0.35} fill="rgba(39,83,216,0.001)"
                    onMouseEnter={() => setHover(el.id)} onMouseLeave={() => setHover(null)}
                    onMouseDown={(e) => { if (ui.tool === 'select' && !space) { e.cancelBubble = true; select(el.id, e.evt.shiftKey) } }} />
                )
              }
              return (
                <Group key={el.id} id={`n_${el.id}`} x={el.x} y={el.y} rotation={el.rotation} draggable={!el.locked && ui.tool === 'select' && !space}
                  onMouseDown={(e) => { if (ui.tool === 'select' && !space) { e.cancelBubble = true; select(el.id, e.evt.shiftKey) } }}
                  onDblClick={() => { if (el.type === 'text') document.getElementById('prop-text')?.focus() }}
                  onDragMove={onDragMove} onDragEnd={onDragEnd} onTransformEnd={onTransformEnd}
                  onMouseEnter={() => setHover(el.id)} onMouseLeave={() => setHover(null)}>
                  <ElementView el={el} ctx={ctx} projectId={project.id} showTokens={ui.showTokens} />
                  {(hover === el.id && !selected.has(el.id)) && <Rect width={el.width} height={el.height} stroke="#2753d8" strokeWidth={1 / zoom} listening={false} />}
                  {overridden.has(el.id) && <Rect width={el.width} height={el.height} stroke="#f59e0b" strokeWidth={1.5 / zoom} dash={[6 / zoom, 3 / zoom]} listening={false} />}
                </Group>
              )
            })}
            {guides.v.map((x, i) => <Line key={`v${i}`} points={[x, -2000, x, 4000]} stroke="#e8318a" strokeWidth={1 / zoom} listening={false} />)}
            {guides.h.map((y, i) => <Line key={`h${i}`} points={[-2000, y, 4000, y]} stroke="#e8318a" strokeWidth={1 / zoom} listening={false} />)}
            {marquee && <Rect x={Math.min(marquee.x0, marquee.x1)} y={Math.min(marquee.y0, marquee.y1)} width={Math.abs(marquee.x1 - marquee.x0)} height={Math.abs(marquee.y1 - marquee.y0)} fill="rgba(39,83,216,0.08)" stroke="#2753d8" strokeWidth={1 / zoom} listening={false} />}
          </Group>
          <Transformer ref={trRef} rotateEnabled flipEnabled={false} ignoreStroke
            keepRatio={ui.selectedIds.length > 1 || (ui.selectedIds.length === 1 && !!els.find((e) => e.id === ui.selectedIds[0])?.keepRatio)}
            rotationSnaps={[0, 45, 90, 135, 180, 225, 270, 315]} rotationSnapTolerance={4}
            boundBoxFunc={(o, n) => (n.width < 4 || n.height < 4 ? o : n)} anchorSize={8} borderStroke="#2753d8" anchorStroke="#2753d8" />
        </Layer>
      </Stage>
      {ui.tool !== 'select' && ui.tool !== 'hand' && <div className="canvas-hint">Click on the page to place the {ui.tool === 'roundrect' ? 'rounded rectangle' : ui.tool}</div>}
      {page.pageMode === 'blank' && <div className="canvas-hint">This page is set to “blank” – it is printed empty. Change it in the Page panel.</div>}
    </div>
  )
}

const round = (v: number) => Math.round(v * 100) / 100

function ElementView({ el, ctx, projectId, showTokens }: { el: Element; ctx: Record<string, string>; projectId: string; showTokens: boolean }) {
  switch (el.type) {
    case 'text': return <TextNode el={el} text={showTokens ? el.text || '' : editorSubstitute(el.text, ctx)} showOverflow />
    case 'image': return <ImageNode el={el} projectId={projectId} />
    case 'vector': return <VectorNode el={el} />
    case 'qr': return <QRNode el={el} text={editorSubstitute(el.content, ctx)} />
    case 'barcode': return <BarcodeNode el={el} text={editorSubstitute(el.content, ctx)} />
    default: return <ShapeNode el={el} />
  }
}

function Grid({ w, h, step, zoom }: { w: number; h: number; step: number; zoom: number }) {
  return (
    <Shape listening={false} sceneFunc={(kctx) => {
      const c = (kctx as any)._context as CanvasRenderingContext2D
      c.save()
      c.strokeStyle = 'rgba(39,83,216,0.13)'
      c.lineWidth = 1 / zoom
      c.beginPath()
      for (let x = step; x < w; x += step) { c.moveTo(x, 0); c.lineTo(x, h) }
      for (let y = step; y < h; y += step) { c.moveTo(0, y); c.lineTo(w, y) }
      c.stroke()
      c.restore()
    }} />
  )
}

function Rulers({ pan, zoom, w, h }: { pan: { x: number; y: number }; zoom: number; w: number; h: number }) {
  const hRef = useRef<HTMLCanvasElement>(null)
  const vRef = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const dpr = window.devicePixelRatio || 1
    const steps = [5, 10, 25, 50, 100, 200, 500]
    const step = steps.find((s) => s * zoom >= 50) || 500
    const draw = (cv: HTMLCanvasElement | null, horizontal: boolean) => {
      if (!cv) return
      const len = horizontal ? w : h
      cv.width = (horizontal ? len : 20) * dpr
      cv.height = (horizontal ? 20 : len) * dpr
      const c = cv.getContext('2d')!
      c.scale(dpr, dpr)
      const css = getComputedStyle(document.documentElement)
      c.fillStyle = css.getPropertyValue('--text-3') || '#888'
      c.strokeStyle = c.fillStyle
      c.font = '9px sans-serif'
      const origin = horizontal ? pan.x : pan.y
      const start = Math.floor(-origin / zoom / step) * step
      for (let v = start; v * zoom + origin < len; v += step / 5) {
        const p = v * zoom + origin
        const major = Math.abs(v % step) < 1e-6
        c.beginPath()
        if (horizontal) { c.moveTo(p, 20); c.lineTo(p, major ? 6 : 15) } else { c.moveTo(20, p); c.lineTo(major ? 6 : 15, p) }
        c.stroke()
        if (major) {
          if (horizontal) c.fillText(String(Math.round(v)), p + 2, 9)
          else { c.save(); c.translate(9, p + 2); c.rotate(-Math.PI / 2); c.fillText(String(Math.round(v)), -c.measureText(String(Math.round(v))).width - 2, 0); c.restore() }
        }
      }
    }
    draw(hRef.current, true)
    draw(vRef.current, false)
  }, [pan.x, pan.y, zoom, w, h])
  return (
    <>
      <canvas ref={hRef} className="ruler h" style={{ left: 0, width: w, height: 20 }} />
      <canvas ref={vRef} className="ruler v" style={{ top: 0, height: h, width: 20 }} />
    </>
  )
}
