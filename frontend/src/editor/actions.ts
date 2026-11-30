import type { Element, Page } from '../types'
import { patchElements, toast, uid, useStore } from '../store'
import { getDefaultFamily } from '../lib/fonts'

const base = (over: Partial<Element>): Element => ({
  id: uid(), type: 'rect', name: 'Element', role: 'decoration', x: 0, y: 0, width: 100, height: 50, rotation: 0, opacity: 1,
  locked: false, visible: true, detached: true, origin: null, ...over,
} as Element)

export function makeText(x: number, y: number, text = 'Double-click to edit text', over: Partial<Element> = {}): Element {
  return base({
    type: 'text', name: 'Text', role: 'text', x, y, width: 240, height: 28, text, fontFamily: getDefaultFamily(), bold: false, italic: false,
    underline: false, fontSize: 16, color: '#1c2333', align: 'left', vAlign: 'top', lineHeight: 1.2, letterSpacing: 0, wrap: true,
    autoFit: false, minFontSize: 6, bgColor: null, strokeColor: null, strokeWidth: 0, shadow: null, ...over,
  })
}

export function makeField(key: string, page: Page): Element {
  const w = Math.min(page.width * 0.6, 420)
  const big = key === 'NAME'
  return makeText((page.width - w) / 2, page.height / 2 - 20, `{${key}}`, {
    name: key === 'NAME' ? 'Participant Name' : key === 'ID_NUMBER' ? 'ID Number' : key.replace(/_/g, ' '),
    role: key === 'NAME' ? 'name' : key === 'ID_NUMBER' ? 'id' : key === 'CERTIFICATE_NUMBER' ? 'certno' : 'custom',
    width: w, height: big ? 46 : 24, fontSize: big ? 30 : 13, bold: big, align: 'center', vAlign: 'middle', wrap: false, autoFit: true, minFontSize: 8,
  })
}

export function makeShape(type: Element['type'], x: number, y: number, rounded = false): Element {
  switch (type) {
    case 'ellipse': return base({ type, name: 'Ellipse', x, y, width: 120, height: 120, fill: '#c7d2fe', stroke: '#2753d8', strokeWidth: 0 })
    case 'line': return base({ type, name: 'Line', role: 'line', x, y, width: 200, height: 10, points: [0, 5, 200, 5], stroke: '#1c2333', strokeWidth: 2 })
    case 'arrow': return base({ type, name: 'Arrow', role: 'line', x, y, width: 200, height: 20, points: [0, 10, 200, 10], stroke: '#1c2333', strokeWidth: 2, headSize: 10 })
    case 'polygon': return base({ type, name: 'Polygon', x, y, width: 120, height: 110, points: [60, 0, 120, 42, 97, 110, 23, 110, 0, 42], fill: '#fde68a', stroke: '#b45309', strokeWidth: 1 })
    default: return base({ type: 'rect', name: rounded ? 'Rounded rectangle' : 'Rectangle', x, y, width: 160, height: 90, fill: '#dbe4ff', stroke: '#2753d8', strokeWidth: 0, cornerRadius: rounded ? 14 : 0 })
  }
}

export function makeImage(assetId: string, w: number, h: number, page: Page, role = 'image'): Element {
  const maxW = page.width * 0.3
  const s = Math.min(1, maxW / w, (page.height * 0.3) / h)
  const width = Math.max(10, w * s * 0.75)
  const height = Math.max(10, h * s * 0.75)
  return base({ type: 'image', name: role === 'signature' ? 'Signature' : role === 'logo' ? 'Logo' : 'Image', role, x: (page.width - width) / 2, y: (page.height - height) / 2, width, height, assetId, keepRatio: true, flipX: false, flipY: false, crop: null })
}

export function makeQR(page: Page): Element {
  return base({ type: 'qr', name: 'QR Code', role: 'qr', x: page.width - 120, y: page.height - 120, width: 80, height: 80, content: 'Certificate {CERTIFICATE_NUMBER} – {NAME}', ecc: 'M', fg: '#000000', bg: '#ffffff', margin: 2 })
}

export function makeBarcode(page: Page): Element {
  return base({ type: 'barcode', name: 'Barcode', role: 'decoration', x: 40, y: page.height - 90, width: 180, height: 50, content: '{CERTIFICATE_NUMBER}', fg: '#000000', bg: '#ffffff', showText: true })
}

// ------------------------------------------------------------------ operations on the current page
function pageIdx() { return useStore.getState().ui.pageIndex }

export function addElement(el: Element) {
  const st = useStore.getState()
  st.update((d) => { d.template.pages[pageIdx()].elements.push(el as any) })
  st.setUI({ selectedIds: [el.id], tool: 'select' })
}

export function deleteSelected() {
  const st = useStore.getState()
  const ids = new Set(st.ui.selectedIds)
  if (!ids.size) return
  st.update((d) => {
    const p = d.template.pages[pageIdx()]
    for (const e of p.elements) if (ids.has(e.id) && e.origin && !p.background.removed.includes(e.origin.key)) p.background.removed.push(e.origin.key)
    p.elements = p.elements.filter((e) => !ids.has(e.id))
    for (const part of d.participants) for (const id of ids) if (part.overrides?.[id]) delete part.overrides[id]
  })
  st.setUI({ selectedIds: [] })
}

let clipboard: Element[] = []
export function copySelected() {
  const st = useStore.getState()
  const p = st.project!.template.pages[pageIdx()]
  clipboard = p.elements.filter((e) => st.ui.selectedIds.includes(e.id)).map((e) => JSON.parse(JSON.stringify(e)))
  if (clipboard.length) toast.info(`Copied ${clipboard.length} element(s)`)
}
export function paste(offset = 12) {
  if (!clipboard.length) return
  const st = useStore.getState()
  const groupMap = new Map<string, string>()
  const copies = clipboard.map((e) => {
    const c: Element = { ...JSON.parse(JSON.stringify(e)), id: uid(), x: e.x + offset, y: e.y + offset, origin: null, detached: true, locked: false }
    if (c.groupId) { if (!groupMap.has(c.groupId)) groupMap.set(c.groupId, uid('g')); c.groupId = groupMap.get(c.groupId) }
    if (c.name && !c.name.endsWith(' copy')) c.name += ' copy'
    return c
  })
  st.update((d) => { d.template.pages[pageIdx()].elements.push(...(copies as any)) })
  st.setUI({ selectedIds: copies.map((c) => c.id) })
  clipboard = copies.map((c) => JSON.parse(JSON.stringify(c)))
}
export function duplicateSelected() { copySelected(); paste() }

export function groupSelected() {
  const st = useStore.getState()
  const ids = st.ui.selectedIds
  if (ids.length < 2) return
  const g = uid('g')
  patchElements(ids.map((id) => ({ id, patch: { groupId: g } })))
}
export function ungroupSelected() {
  const st = useStore.getState()
  patchElements(st.ui.selectedIds.map((id) => ({ id, patch: { groupId: null } })))
}

export function reorder(dir: 'up' | 'down' | 'top' | 'bottom') {
  const st = useStore.getState()
  const ids = new Set(st.ui.selectedIds)
  st.update((d) => {
    const els = d.template.pages[pageIdx()].elements
    const sel = els.filter((e) => ids.has(e.id))
    const rest = els.filter((e) => !ids.has(e.id))
    if (dir === 'top') { d.template.pages[pageIdx()].elements = [...rest, ...sel]; return }
    if (dir === 'bottom') { d.template.pages[pageIdx()].elements = [...sel, ...rest]; return }
    const arr = [...els]
    const order = dir === 'up' ? [...arr.keys()].reverse() : [...arr.keys()]
    for (const i of order) {
      if (!ids.has(arr[i].id)) continue
      const j = dir === 'up' ? i + 1 : i - 1
      if (j < 0 || j >= arr.length || ids.has(arr[j].id)) continue
      ;[arr[i], arr[j]] = [arr[j], arr[i]]
    }
    d.template.pages[pageIdx()].elements = arr
  })
}

export function align(mode: 'left' | 'hcenter' | 'right' | 'top' | 'vcenter' | 'bottom', toPage: boolean) {
  const st = useStore.getState()
  const p = st.project!.template.pages[pageIdx()]
  const sel = p.elements.filter((e) => st.ui.selectedIds.includes(e.id))
  if (!sel.length) return
  const box = toPage || sel.length === 1 ? { x0: 0, y0: 0, x1: p.width, y1: p.height } : {
    x0: Math.min(...sel.map((e) => e.x)), y0: Math.min(...sel.map((e) => e.y)),
    x1: Math.max(...sel.map((e) => e.x + e.width)), y1: Math.max(...sel.map((e) => e.y + e.height)),
  }
  patchElements(sel.map((e) => {
    const patch: Partial<Element> = {}
    if (mode === 'left') patch.x = box.x0
    if (mode === 'right') patch.x = box.x1 - e.width
    if (mode === 'hcenter') patch.x = (box.x0 + box.x1) / 2 - e.width / 2
    if (mode === 'top') patch.y = box.y0
    if (mode === 'bottom') patch.y = box.y1 - e.height
    if (mode === 'vcenter') patch.y = (box.y0 + box.y1) / 2 - e.height / 2
    return { id: e.id, patch }
  }))
}

export function distribute(axis: 'h' | 'v') {
  const st = useStore.getState()
  const p = st.project!.template.pages[pageIdx()]
  const sel = p.elements.filter((e) => st.ui.selectedIds.includes(e.id))
  if (sel.length < 3) return toast.info('Select at least 3 elements to distribute.')
  const key = axis === 'h' ? 'x' : 'y'
  const size = axis === 'h' ? 'width' : 'height'
  const sorted = [...sel].sort((a, b) => a[key] - b[key])
  const start = sorted[0][key]
  const end = sorted[sorted.length - 1][key] + sorted[sorted.length - 1][size]
  const total = sorted.reduce((s, e) => s + e[size], 0)
  const gap = (end - start - total) / (sorted.length - 1)
  let cur = start
  patchElements(sorted.map((e) => { const patch = { [key]: cur } as Partial<Element>; cur += e[size] + gap; return { id: e.id, patch } }))
}

export function detach(ids: string[], value = true) {
  const st = useStore.getState()
  st.update((d) => {
    const p = d.template.pages[pageIdx()]
    for (const e of p.elements) {
      if (!ids.includes(e.id) || !e.origin) continue
      // images sharing the same PDF image object must be detached together
      const sibs = e.origin.kind === 'image' && e.origin.xref ? p.elements.filter((x) => x.origin?.kind === 'image' && x.origin?.xref === e.origin!.xref) : [e]
      for (const s of sibs) {
        s.detached = value
        const k = s.origin!.key
        if (value && !p.background.removed.includes(k)) p.background.removed.push(k)
        if (!value) p.background.removed = p.background.removed.filter((x) => x !== k)
      }
    }
  })
}
