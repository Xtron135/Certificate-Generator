import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Barcode, Braces, ChevronFirst, ChevronLast, ChevronLeft, ChevronRight, Circle, Eye, FileImage, FileSearch, Grid3x3, Hand, ImagePlus, Magnet, Minus, MousePointer2, MoveRight, PenLine, Pentagon, Plus, QrCode, Ruler, Square, SquareDashed, Stamp, Type, UserPen } from 'lucide-react'
import { api } from '../api'
import { toast, useStore } from '../store'
import { Menu, StatusBadge } from '../components/ui'
import { Canvas, type CanvasApi } from '../editor/Canvas'
import { Properties } from '../editor/Properties'
import { FieldsPanel, LayersPanel, PagesPanel, QCPanel } from '../editor/Panels'
import { addElement, copySelected, deleteSelected, duplicateSelected, groupSelected, makeBarcode, makeField, makeImage, makeQR, paste, ungroupSelected } from '../editor/actions'
import { availableFields, formatCertNumber, tokensIn } from '../lib/fields'
import { loadFamilies } from '../lib/fonts'
import { patchElements } from '../store'

type SideTab = 'design' | 'layers' | 'pages' | 'fields' | 'check'

export function ReviewStep() {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const setUI = useStore((s) => s.setUI)
  const update = useStore((s) => s.update)
  const qc = useStore((s) => s.qc)
  const [tab, setTab] = useState<SideTab>('design')
  const [search, setSearch] = useState('')
  const canvasApi = useRef<CanvasApi | null>(null)
  const imgRef = useRef<HTMLInputElement>(null)
  const [imgRole, setImgRole] = useState('image')
  const page = project.template.pages[Math.min(ui.pageIndex, project.template.pages.length - 1)]
  const parts = project.participants
  const fields = useMemo(() => availableFields(project), [project.globals, parts.length])

  useEffect(() => { loadFamilies(project.id).catch(() => {}) }, [project.id])
  useEffect(() => {
    const usesCertNo = project.template.pages.some((p) => p.elements.some((e) => tokensIn(e.text || e.content).includes('CERTIFICATE_NUMBER')))
    if (usesCertNo && parts.length && parts.every((p) => !p.certNo)) {
      const cn = project.certNumber
      update((d) => { d.certNumber.enabled = true; d.certNumber.autoAssign = true; d.participants.forEach((p, i) => { p.certNo = formatCertNumber(cn.format, cn.start + i, cn.digits, cn.year, cn.prefix) }) })
      toast.info(`Certificate numbers ${formatCertNumber(cn.format, cn.start, cn.digits, cn.year, cn.prefix)}… were assigned automatically. Change the format in the Fields tab.`)
    }
  }, [])
  useEffect(() => { if (ui.pageIndex >= project.template.pages.length) setUI({ pageIndex: 0 }) }, [project.template.pages.length])
  useEffect(() => { if (ui.participantIndex >= parts.length && parts.length) setUI({ participantIndex: parts.length - 1 }) }, [parts.length])

  // navigation over participants (optionally only problematic ones)
  const navList = useMemo(() => {
    if (ui.onlyProblems && qc) return qc.participants.filter((p) => p.status !== 'ok').map((p) => p.index)
    return parts.map((_, i) => i)
  }, [ui.onlyProblems, qc, parts.length])
  const navPos = navList.indexOf(ui.participantIndex)
  const go = (pos: number) => { if (navList.length) setUI({ participantIndex: navList[Math.max(0, Math.min(navList.length - 1, pos))] }) }
  const qcEntry = qc?.participants.find((p) => p.index === ui.participantIndex)

  // keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (t.matches('input, textarea, select') || t.isContentEditable) return
      const mod = e.ctrlKey || e.metaKey
      const st = useStore.getState()
      const sel = st.ui.selectedIds
      if ((e.key === 'Delete' || e.key === 'Backspace') && sel.length) { e.preventDefault(); deleteSelected() }
      else if (mod && e.key.toLowerCase() === 'c') { copySelected() }
      else if (mod && e.key.toLowerCase() === 'v') { e.preventDefault(); paste() }
      else if (mod && e.key.toLowerCase() === 'd') { e.preventDefault(); duplicateSelected() }
      else if (mod && e.key.toLowerCase() === 'g') { e.preventDefault(); e.shiftKey ? ungroupSelected() : groupSelected() }
      else if (mod && e.key.toLowerCase() === 'a') { e.preventDefault(); setUI({ selectedIds: page.elements.filter((x) => (!x.origin || x.detached) && !x.locked && x.visible).map((x) => x.id) }) }
      else if (e.key === 'Escape') setUI({ selectedIds: [], tool: 'select' })
      else if (e.key === '0' && !mod) canvasApi.current?.fit()
      else if ((e.key === '+' || e.key === '=') && !mod) canvasApi.current?.zoomTo(st.ui.zoom * 1.2)
      else if (e.key === '-' && !mod) canvasApi.current?.zoomTo(st.ui.zoom / 1.2)
      else if (e.key === 'PageDown') { e.preventDefault(); go(navPos + 1) }
      else if (e.key === 'PageUp') { e.preventDefault(); go(navPos - 1) }
      else if (e.key.startsWith('Arrow') && sel.length) {
        e.preventDefault()
        const d = e.shiftKey ? 10 : 1
        const dx = e.key === 'ArrowLeft' ? -d : e.key === 'ArrowRight' ? d : 0
        const dy = e.key === 'ArrowUp' ? -d : e.key === 'ArrowDown' ? d : 0
        const els = page.elements.filter((x) => sel.includes(x.id) && !x.locked && (!x.origin || x.detached))
        const pi = st.project!.participants[st.ui.participantIndex]
        patchElements(els.map((x) => { const ov = st.ui.overrideMode ? pi?.overrides?.[x.id] : undefined; return { id: x.id, patch: { x: (ov?.x ?? x.x) + dx, y: (ov?.y ?? x.y) + dy } } }))
      }
      else if (!mod && e.key.toLowerCase() === 'v') setUI({ tool: 'select' })
      else if (!mod && e.key.toLowerCase() === 't') setUI({ tool: 'text' })
      else if (!mod && e.key.toLowerCase() === 'r') setUI({ tool: 'rect' })
      else if (!mod && e.key.toLowerCase() === 'h') setUI({ tool: 'hand' })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [page, navPos, navList])

  useEffect(() => { if (ui.selectedIds.length) setTab('design') }, [ui.selectedIds.join(',')])

  const uploadImage = async (f: File) => {
    try {
      const r = await api.upload(`/api/projects/${project.id}/assets`, f)
      addElement(makeImage(r.assetId, r.width, r.height, page, imgRole))
    } catch (e) { toast.error(e) }
  }
  const previewPdf = async () => {
    try {
      const blob = await api.postBlob(`/api/projects/${project.id}/preview`, { project, index: ui.participantIndex })
      const url = URL.createObjectURL(blob)
      window.open(url, '_blank')
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } catch (e) { toast.error(e) }
  }
  const jump = (index: number, pageIdx?: number, elementId?: string) => {
    setUI({ participantIndex: index, pageIndex: pageIdx ?? ui.pageIndex, selectedIds: elementId ? [elementId] : [] })
  }
  const doSearch = (v: string) => {
    setSearch(v)
    const q = v.trim().toLowerCase()
    if (!q) return
    const qd = q.replace(/\D/g, '')
    const i = parts.findIndex((p) => p.name.toLowerCase().includes(q) || (qd.length >= 3 && p.idNumber.replace(/\D/g, '').includes(qd)))
    if (i >= 0) setUI({ participantIndex: i })
  }
  const tool = (t: typeof ui.tool, icon: React.ReactNode, title: string) => (
    <button className={`btn ${ui.tool === t ? 'active' : 'ghost'}`} title={title} onClick={() => setUI({ tool: t, selectedIds: [] })}>{icon}</button>
  )
  const participant = parts[ui.participantIndex]

  return (
    <div className="editor">
      <div className="editor-toolbar">
        <div className="page-tabs">
          {project.template.pages.map((p, i) => <button key={p.id} className={`page-tab ${i === ui.pageIndex ? 'on' : ''}`} onClick={() => setUI({ pageIndex: i, selectedIds: [] })}>{i + 1}. {p.name}</button>)}
        </div>
        <span className="divider" />
        <button className="btn sm icon ghost" title="Zoom out (-)" onClick={() => canvasApi.current?.zoomTo(ui.zoom / 1.2)}><Minus size={15} /></button>
        <span className="small" style={{ width: 44, textAlign: 'center' }}>{Math.round(ui.zoom * 100)}%</span>
        <button className="btn sm icon ghost" title="Zoom in (+)" onClick={() => canvasApi.current?.zoomTo(ui.zoom * 1.2)}><Plus size={15} /></button>
        <button className="btn sm ghost" title="Fit to screen (0)" onClick={() => canvasApi.current?.fit()}>Fit</button>
        <button className="btn sm ghost" title="Actual size" onClick={() => canvasApi.current?.zoomTo(1)}>100%</button>
        <span className="divider" />
        <button className={`btn sm icon ${ui.showGrid ? 'active' : 'ghost'}`} title="Grid" onClick={() => setUI({ showGrid: !ui.showGrid })}><Grid3x3 size={15} /></button>
        <button className={`btn sm icon ${ui.snap ? 'active' : 'ghost'}`} title="Snap to guides / grid" onClick={() => setUI({ snap: !ui.snap })}><Magnet size={15} /></button>
        <button className={`btn sm icon ${ui.showRulers ? 'active' : 'ghost'}`} title="Rulers (points)" onClick={() => setUI({ showRulers: !ui.showRulers })}><Ruler size={15} /></button>
        <button className={`btn sm icon ${ui.showDetected ? 'active' : 'ghost'}`} title="Outline original-background elements" onClick={() => setUI({ showDetected: !ui.showDetected })}><SquareDashed size={15} /></button>
        <button className={`btn sm ${ui.showTokens ? 'active' : 'ghost'}`} title="Show field names instead of participant data" onClick={() => setUI({ showTokens: !ui.showTokens })}><Braces size={15} /> Fields</button>
        <span className="spacer" />
        <button className="btn sm" onClick={previewPdf} title="Render this participant exactly as it will be exported"><FileSearch size={15} /> Preview PDF</button>
      </div>

      <div className="tools">
        {tool('select', <MousePointer2 size={18} />, 'Select (V)')}
        {tool('hand', <Hand size={18} />, 'Pan (H or hold Space)')}
        {tool('text', <Type size={18} />, 'Text (T)')}
        <Menu left trigger={(t) => <button className="btn ghost" title="Insert dynamic field" onClick={t}><Braces size={18} /></button>}>
          {(close) => fields.map((f) => <button key={f.key} onClick={() => { close(); addElement(makeField(f.key, page)) }}><span className="mono small">{`{${f.key}}`}</span> <span className="muted small">{f.label}</span></button>)}
        </Menu>
        {tool('rect', <Square size={18} />, 'Rectangle (R)')}
        {tool('roundrect', <SquareDashed size={18} style={{ borderRadius: 6 }} />, 'Rounded rectangle')}
        {tool('ellipse', <Circle size={18} />, 'Circle / ellipse')}
        {tool('line', <PenLine size={18} />, 'Line')}
        {tool('arrow', <MoveRight size={18} />, 'Arrow')}
        {tool('polygon', <Pentagon size={18} />, 'Polygon')}
        <button className="btn ghost" title="Image" onClick={() => { setImgRole('image'); imgRef.current?.click() }}><ImagePlus size={18} /></button>
        <button className="btn ghost" title="Logo" onClick={() => { setImgRole('logo'); imgRef.current?.click() }}><Stamp size={18} /></button>
        <button className="btn ghost" title="Signature image" onClick={() => { setImgRole('signature'); imgRef.current?.click() }}><FileImage size={18} /></button>
        <button className="btn ghost" title="QR code" onClick={() => addElement(makeQR(page))}><QrCode size={18} /></button>
        <button className="btn ghost" title="Barcode (Code 128)" onClick={() => addElement(makeBarcode(page))}><Barcode size={18} /></button>
        <input ref={imgRef} type="file" accept="image/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadImage(f); e.target.value = '' }} />
      </div>

      <Canvas apiRef={canvasApi} />

      <aside className="side">
        <div className="side-tabs">
          {(['design', 'layers', 'pages', 'fields', 'check'] as SideTab[]).map((t) => (
            <button key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t === 'design' ? 'Design' : t === 'layers' ? 'Layers' : t === 'pages' ? 'Pages' : t === 'fields' ? 'Fields' : 'Check'}</button>
          ))}
        </div>
        {tab === 'design' && <Properties />}
        {tab === 'layers' && <LayersPanel />}
        {tab === 'pages' && <PagesPanel />}
        {tab === 'fields' && <FieldsPanel />}
        {tab === 'check' && <QCPanel onJump={jump} />}
      </aside>

      <div className="participant-bar">
        <button className="btn sm" onClick={() => update((d) => { d.step = 2 }, { history: false })}><ArrowLeft size={14} /> Data</button>
        <span className="divider" style={{ width: 1, height: 22, background: 'var(--border)' }} />
        {parts.length ? (
          <>
            <button className="btn sm icon" title="First" onClick={() => go(0)}><ChevronFirst size={15} /></button>
            <button className="btn sm icon" title="Previous (Page Up)" onClick={() => go(navPos - 1)}><ChevronLeft size={15} /></button>
            <span className="small" style={{ minWidth: 150, textAlign: 'center' }}>
              Participant <input className="input sm" style={{ width: 54, textAlign: 'center' }} value={ui.participantIndex + 1}
                onChange={(e) => { const v = parseInt(e.target.value); if (v >= 1 && v <= parts.length) setUI({ participantIndex: v - 1 }) }} /> of {parts.length}
            </span>
            <button className="btn sm icon" title="Next (Page Down)" onClick={() => go(navPos + 1)}><ChevronRight size={15} /></button>
            <button className="btn sm icon" title="Last" onClick={() => go(navList.length - 1)}><ChevronLast size={15} /></button>
            <input className="input sm" list="participant-list" placeholder="Search name / ID" style={{ width: 180 }} value={search} onChange={(e) => doSearch(e.target.value)} />
            <datalist id="participant-list">{parts.slice(0, 2000).map((p) => <option key={p.uid} value={p.name}>{p.idNumber}</option>)}</datalist>
            <span className="small" style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}><b>{participant?.name}</b> <span className="mono muted">{participant?.idNumber}</span></span>
            {qcEntry && <span title={qcEntry.issues.map((x) => x.message).join('\n')}><StatusBadge status={qcEntry.status} /></span>}
            {ui.onlyProblems && <span className="badge warning">problems only</span>}
            <label className="check small right" title="When on, changes you make apply only to this participant (e.g. a long name that needs a smaller font)">
              <input type="checkbox" checked={ui.overrideMode} onChange={(e) => setUI({ overrideMode: e.target.checked })} /> <UserPen size={14} /> This participant only
            </label>
          </>
        ) : <span className="small muted">No participants yet – showing field names. <button className="btn xs" onClick={() => update((d) => { d.step = 2 }, { history: false })}>Add participants</button></span>}
        <button className={`btn sm primary ${parts.length ? '' : 'right'}`} disabled={!parts.length} onClick={() => update((d) => { d.step = 4 }, { history: false })}>Continue to export <ArrowRight size={14} /></button>
      </div>
    </div>
  )
}

export { Eye }
