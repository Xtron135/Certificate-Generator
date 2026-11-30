import { useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, CheckCircle2, FileUp, Hand, Image as ImageIcon, Plus, RotateCcw, RotateCw, ScanText, Shapes, Sparkles, Trash2, Type, Wand2, ZoomIn } from 'lucide-react'
import { api } from '../api'
import { confirmDialog, toast, uid, useStore } from '../store'
import { BlockingOverlay, Modal } from '../components/ui'
import type { ArrangementItem, Element, Page, Project } from '../types'
import { getDefaultFamily } from '../lib/fonts'
import { normKey, tokensIn } from '../lib/fields'

const ROLES: [string, string][] = [
  ['name', 'Participant Name'], ['id', 'ID Number'], ['certno', 'Certificate Number'], ['title', 'Certificate Title'], ['subtitle', 'Subtitle'],
  ['course', 'Course / Workshop'], ['date', 'Date'], ['venue', 'Venue'], ['trainer', 'Trainer'], ['organization', 'Organization'],
  ['signature', 'Signature'], ['signature_text', 'Signature Text'], ['footer', 'Footer'], ['label', 'Label'], ['text', 'Text'],
  ['logo', 'Logo'], ['image', 'Image'], ['qr', 'QR Code'], ['background', 'Background'], ['watermark', 'Watermark'], ['border', 'Border'],
  ['line', 'Line'], ['section', 'Coloured Section'], ['decoration', 'Decoration'], ['custom', 'Custom field'],
]
const ROLE_TOKEN: Record<string, string> = { name: 'NAME', id: 'ID_NUMBER', certno: 'CERTIFICATE_NUMBER', course: 'COURSE_NAME', date: 'DATE', venue: 'VENUE', trainer: 'TRAINER' }

export function TemplateStep() {
  const project = useStore((s) => s.project)!
  const update = useStore((s) => s.update)
  const status = useStore((s) => s.status)
  const settings = useStore((s) => s.settings)
  const [busy, setBusy] = useState<string | null>(null)
  const [over, setOver] = useState(false)
  const [zoomPage, setZoomPage] = useState<number | null>(null)
  const [ocr, setOcr] = useState(true)
  const [mode, setMode] = useState<'hybrid' | 'full'>('hybrid')
  const [useAi, setUseAi] = useState(false)
  const [arrangementDirty, setArrangementDirty] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const analysed = project.template.pages.length > 0

  const upload = async (f: File) => {
    if (!/\.pdf$/i.test(f.name) && f.type !== 'application/pdf') return toast.error({ message: 'Please choose a PDF file.' })
    if (analysed && !(await confirmDialog({ title: 'Replace template', message: 'Uploading a new PDF replaces the current template and its layout edits. Participant data is kept.', confirmLabel: 'Replace' }))) return
    setBusy('Uploading and reading the PDF…')
    try {
      const res = await api.upload(`/api/projects/${project.id}/template`, f)
      update((d) => {
        d.source = res.source
        d.arrangement = res.arrangement
        d.template = { pages: [] }
        if (!d.name || d.name === 'Untitled certificate') d.name = f.name.replace(/\.pdf$/i, '')
      })
      setArrangementDirty(false)
      toast.success(`Loaded ${res.source.pages.length} page(s). Next: choose pages and analyse.`)
    } catch (e) { toast.error(e) } finally { setBusy(null) }
  }

  const setArr = (fn: (a: ArrangementItem[]) => ArrangementItem[]) => {
    update((d) => { d.arrangement = fn(JSON.parse(JSON.stringify(d.arrangement))) })
    setArrangementDirty(true)
  }
  const included = new Set(project.arrangement.filter((a) => !a.blank).map((a) => a.source))

  const runAnalysis = async (manual = false) => {
    if (!project.arrangement.length) return toast.error({ message: 'Select at least one page.' })
    if (analysed && !(await confirmDialog({ title: manual ? 'Start manual editing' : 'Analyse again', message: 'This rebuilds the template from the PDF. Layout changes you made on the Review page will be replaced.', confirmLabel: 'Continue' }))) return
    setBusy(manual ? 'Preparing pages…' : 'Analysing template… recognising text, images and shapes')
    try {
      await api.post(`/api/projects/${project.id}/arrange`, { arrangement: project.arrangement })
      let pages: Page[]
      let res: any = null
      if (manual) {
        res = await api.post(`/api/projects/${project.id}/manual`)
        pages = res.pages
      } else {
        res = await api.post(`/api/projects/${project.id}/analyze`, { ocr, mode, useAi, names: project.arrangement.map((a) => a.name) })
        pages = res.pages
      }
      update((d) => {
        pages.forEach((p, i) => {
          const a = d.arrangement[i]
          p.name = a?.name || p.name || `Page ${i + 1}`
          if (a?.blank) { p.pageMode = 'blank'; p.background.type = 'none' }
        })
        d.template = { pages }
        if (res?.projectFontIds) d.projectFontIds = res.projectFontIds
        d.analysisReport = manual ? null : res.report
        if (!manual && res.report?.some((r: any) => r.hasCertNo)) {
          const h = res.certNumberHint
          Object.assign(d.certNumber, { enabled: true, autoAssign: true }, h ? { format: h.format, start: h.start, digits: h.digits, prefix: '' } : {})
        }
        const found: Record<string, string> = res?.globals || {}
        for (const [k, v] of Object.entries(found)) {
          const g = d.globals.find((x) => normKey(x.key) === k)
          if (g) { if (!g.value) g.value = v } else d.globals.push({ key: k, label: k.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase()), value: v })
        }
        // make sure every token used has a global (except participant fields)
        for (const p of pages) for (const el of p.elements) for (const t of tokensIn(el.text || el.content)) {
          if (!['NAME', 'ID_NUMBER', 'CERTIFICATE_NUMBER', 'INDEX'].includes(t) && !d.globals.some((g) => normKey(g.key) === t)) d.globals.push({ key: t, label: t, value: '' })
        }
      })
      setArrangementDirty(false)
      const loose = res?.report?.flatMap((r: any) => r.warnings) || []
      loose.forEach((w: string) => toast.warning(w))
      if (!manual) {
        const hasName = res.report.some((r: any) => r.hasName)
        toast[hasName ? 'success' : 'warning'](hasName ? 'Template analysed. Check the detected elements below.' : 'Analysis finished, but no participant name field was found. Add one below.')
        if (res.report.some((r: any) => r.hasCertNo)) toast.info(res.certNumberHint ? `Certificate ID field found (example “${res.certNumberHint.sample}”). Set the starting number on the Participant Data step.` : 'Certificate ID field found. Set the starting number on the Participant Data step.')
      }
    } catch (e) { toast.error(e) } finally { setBusy(null) }
  }

  if (!project.source) {
    return (
      <div className="page-wrap">
        <h2>Step 1 · Upload your certificate template</h2>
        <p className="muted">Use a PDF exported from Canva, Word, PowerPoint, Illustrator or a scanned certificate. Single-page, double-sided and multi-page certificates are supported.</p>
        <div className={`dropzone ${over ? 'over' : ''}`} style={{ marginTop: 16 }}
          onClick={() => fileRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) upload(f) }}>
          <FileUp size={44} />
          <h3 style={{ marginTop: 10 }}>Drop your PDF template here or click to browse</h3>
          <p className="muted small">PDF up to 200 MB · portrait or landscape · any page size</p>
        </div>
        <input ref={fileRef} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = '' }} />
        <p className="small muted" style={{ marginTop: 16 }}>Tip: include placeholders such as <span className="kbd">{'{NAME}'}</span> and <span className="kbd">{'{IC_NUMBER}'}</span> in your design for the most accurate detection — but templates without placeholders work too.</p>
        {busy && <BlockingOverlay message={busy} />}
      </div>
    )
  }

  const src = project.source
  const certPages = project.arrangement.length
  return (
    <div>
      <div className="page-wrap">
        <div className="row" style={{ marginBottom: 12 }}>
          <div className="grow">
            <h2>Step 1 · Template setup</h2>
            <p className="muted small">{src.filename} · {src.pages.length} page(s) in the PDF · each certificate will have <b>{certPages}</b> page(s): {project.arrangement.map((a) => a.name).join(' → ')}</p>
          </div>
          <button className="btn" onClick={() => fileRef.current?.click()}><FileUp size={16} /> Replace PDF</button>
          <input ref={fileRef} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = '' }} />
        </div>

        <div className="card">
          <div className="card-head">
            <h3>Certificate pages</h3>
            <span className="muted small">Choose, order and rotate the pages that make up <b>one</b> certificate.</span>
            <button className="btn sm right" onClick={() => setArr((a) => [...a, { source: -1, rotation: 0, name: 'Blank back', blank: true, width: src.pages[0].width, height: src.pages[0].height }])}><Plus size={14} /> Add blank page</button>
          </div>
          <div className="thumbs">
            {project.arrangement.map((a, i) => (
              <div key={`${a.source}-${i}`} className="thumb">
                <div className="img" onClick={() => !a.blank && setZoomPage(a.source)}>
                  {a.blank ? <span className="muted small">Blank page</span> :
                    <img src={`/api/projects/${project.id}/source/${a.source}.png?zoom=0.35`} style={{ transform: `rotate(${a.rotation}deg)`, maxHeight: a.rotation % 180 ? 140 : undefined }} alt={`Page ${a.source + 1}`} />}
                </div>
                <div className="row">
                  <span className="badge info">#{i + 1}</span>
                  <input className="input sm grow" value={a.name} aria-label="Page name" onChange={(e) => setArr((arr) => { arr[i].name = e.target.value; return arr })} />
                </div>
                <div className="row" style={{ gap: 4 }}>
                  {!a.blank && <span className="tiny muted">PDF page {a.source + 1} · {src.pages[a.source]?.kind}</span>}
                  <span className="spacer" />
                  <button className="btn xs icon" title="Move earlier" disabled={i === 0} onClick={() => setArr((arr) => { [arr[i - 1], arr[i]] = [arr[i], arr[i - 1]]; return arr })}><ArrowLeft size={13} /></button>
                  <button className="btn xs icon" title="Move later" disabled={i === project.arrangement.length - 1} onClick={() => setArr((arr) => { [arr[i + 1], arr[i]] = [arr[i], arr[i + 1]]; return arr })}><ArrowRight size={13} /></button>
                  {!a.blank && <button className="btn xs icon" title="Rotate left" onClick={() => setArr((arr) => { arr[i].rotation = (arr[i].rotation + 270) % 360; return arr })}><RotateCcw size={13} /></button>}
                  {!a.blank && <button className="btn xs icon" title="Rotate right" onClick={() => setArr((arr) => { arr[i].rotation = (arr[i].rotation + 90) % 360; return arr })}><RotateCw size={13} /></button>}
                  <button className="btn xs icon danger" title="Remove from certificate" disabled={project.arrangement.length === 1} onClick={() => setArr((arr) => arr.filter((_, j) => j !== i))}><Trash2 size={13} /></button>
                </div>
              </div>
            ))}
            {src.pages.filter((p) => !included.has(p.index)).map((p) => (
              <div key={`ex-${p.index}`} className="thumb excluded">
                <div className="img" onClick={() => setZoomPage(p.index)}><img src={`/api/projects/${project.id}/source/${p.index}.png?zoom=0.35`} alt="" /></div>
                <span className="small muted">PDF page {p.index + 1} – not used</span>
                <button className="btn sm" onClick={() => setArr((arr) => [...arr, { source: p.index, rotation: 0, name: `Page ${arr.length + 1}` }])}><Plus size={14} /> Add to certificate</button>
              </div>
            ))}
          </div>
          {arrangementDirty && analysed && <div className="callout warn" style={{ marginTop: 12 }}>Page selection changed. Analyse again (or start manual editing) to apply it.</div>}
        </div>

        <div className="card">
          <div className="card-head"><h3>Analyse template</h3></div>
          <div className="grid2">
            <div className="col">
              <span className="small muted">Reconstruction mode</span>
              <div className="seg">
                <button className={mode === 'hybrid' ? 'on' : ''} onClick={() => setMode('hybrid')}>Preserve original design</button>
                <button className={mode === 'full' ? 'on' : ''} onClick={() => setMode('full')}>Fully editable</button>
              </div>
              <p className="small muted">{mode === 'hybrid'
                ? 'Recommended. The original page stays pixel-perfect; detected fields become editable and any other element can be made editable with one click.'
                : 'Every text, image and shape becomes a separate editable object. Fonts are matched to installed fonts, so text may differ slightly from the original.'}</p>
            </div>
            <div className="col">
              <label className="check"><input type="checkbox" checked={ocr} onChange={(e) => setOcr(e.target.checked)} /> <ScanText size={15} /> Recognise text in scanned pages (OCR)</label>
              {status && !status.ocr?.available && <span className="small" style={{ color: 'var(--warn)' }}>Tesseract OCR is not installed – scanned pages will need manual fields. See Settings.</span>}
              <label className="check" title={settings?.ai?.provider !== 'ollama' ? 'Configure a local Ollama model in Settings to use this' : ''}>
                <input type="checkbox" disabled={settings?.ai?.provider !== 'ollama'} checked={useAi} onChange={(e) => setUseAi(e.target.checked)} /> <Sparkles size={15} /> Ask local AI model (Ollama) to label text
              </label>
              <span className="tiny muted">Only template text is shared with the local model — never participant data.</span>
            </div>
          </div>
          <div className="row" style={{ marginTop: 14 }}>
            <button className="btn primary lg" onClick={() => runAnalysis(false)}><Wand2 size={18} /> {analysed ? 'Analyse again' : 'AI Analyse Template'}</button>
            <button className="btn lg" onClick={() => runAnalysis(true)}><Hand size={18} /> Manual editing</button>
          </div>
        </div>

        {analysed && <DetectionReview project={project} />}
      </div>
      <div className="footer-nav">
        <span className="muted small">Your work is saved automatically.</span>
        <button className="btn primary" disabled={!analysed} onClick={() => update((d) => { d.step = 2 }, { history: false })}>Continue to participant data <ArrowRight size={16} /></button>
      </div>
      {zoomPage !== null && <ZoomModal project={project} index={zoomPage} onClose={() => setZoomPage(null)} />}
      {busy && <BlockingOverlay message={busy} />}
    </div>
  )
}

function ZoomModal({ project, index, onClose }: { project: Project; index: number; onClose: () => void }) {
  const [zoom, setZoom] = useState(1)
  const [rot, setRot] = useState(0)
  return (
    <Modal title={`PDF page ${index + 1}`} onClose={onClose} size="full">
      <div className="row" style={{ marginBottom: 10 }}>
        <ZoomIn size={16} /><input type="range" min={0.25} max={3} step={0.25} value={zoom} onChange={(e) => setZoom(+e.target.value)} /> <span className="small">{Math.round(zoom * 100)}%</span>
        <button className="btn sm" onClick={() => setRot((r) => (r + 270) % 360)}><RotateCcw size={14} /></button>
        <button className="btn sm" onClick={() => setRot((r) => (r + 90) % 360)}><RotateCw size={14} /></button>
        <span className="small muted">(Viewing only – rotate pages for the certificate with the buttons under each thumbnail.)</span>
      </div>
      <div style={{ overflow: 'auto', background: 'var(--canvas-bg)', padding: 20, borderRadius: 8, textAlign: 'center' }}>
        <img src={`/api/projects/${project.id}/source/${index}.png?zoom=${zoom * 1.4}&rot=${rot}`} style={{ width: `${zoom * 100}%`, maxWidth: 'none', boxShadow: 'var(--shadow-lg)' }} alt="" />
      </div>
    </Modal>
  )
}

function DetectionReview({ project }: { project: Project }) {
  const update = useStore((s) => s.update)
  const [pi, setPi] = useState(0)
  const [sel, setSel] = useState<string | null>(null)
  const [filter, setFilter] = useState<'all' | 'text' | 'image' | 'vector'>('all')
  const page = project.template.pages[Math.min(pi, project.template.pages.length - 1)]
  const report = project.analysisReport?.[pi]
  const hasName = project.template.pages.some((p) => p.elements.some((e) => tokensIn(e.text).includes('NAME')))
  const hasId = project.template.pages.some((p) => p.elements.some((e) => tokensIn(e.text).includes('ID_NUMBER')))
  const hasCert = project.template.pages.some((p) => p.elements.some((e) => tokensIn(e.text || e.content).includes('CERTIFICATE_NUMBER')))
  const [imgW, setImgW] = useState(600)

  const els = useMemo(() => page.elements.filter((e) => filter === 'all' || (filter === 'vector' ? ['vector', 'rect', 'ellipse', 'line', 'arrow', 'polygon'].includes(e.type) : e.type === filter)), [page, filter])

  const mutate = (id: string, fn: (el: Element, p: Page) => void) => update((d) => {
    const p = d.template.pages[pi]
    const el = p.elements.find((e) => e.id === id)
    if (el) fn(el as Element, p as Page)
    p.background.removed = Array.from(new Set(p.elements.filter((e) => e.origin && e.detached).map((e) => e.origin!.key).concat(p.background.removed.filter((k) => !p.elements.some((e) => e.origin?.key === k)))))
  })

  const setRole = (id: string, role: string) => mutate(id, (el) => {
    el.role = role
    const tok = ROLE_TOKEN[role]
    if (el.type === 'text' && tok && !tokensIn(el.text).includes(tok)) {
      ;(el as any).sourceText = (el as any).sourceText ?? el.text
      el.text = `{${tok}}`
      el.detached = true
      el.autoFit = true
      el.wrap = false
      el.minFontSize = Math.max(6, Math.round((el.fontSize || 12) * 0.45))
    }
  })
  const toggleDynamic = (el: Element) => mutate(el.id, (e) => {
    if (tokensIn(e.text).length) {
      e.text = (e as any).sourceText ?? e.text?.replace(/\{[^}]+\}/g, '').trim()
      if (e.role in ROLE_TOKEN) e.role = 'text'
    } else {
      const key = e.suggest || ROLE_TOKEN[e.role] || 'NAME'
      ;(e as any).sourceText = e.text
      e.text = `{${key}}`
      e.detached = true
      e.autoFit = true
      if (key === 'NAME') e.role = 'name'
    }
  })
  const setDetached = (el: Element, v: boolean) => mutate(el.id, (e) => { e.detached = v })
  const remove = (el: Element) => update((d) => {
    const p = d.template.pages[pi]
    p.elements = p.elements.filter((e) => e.id !== el.id)
    if (el.origin && !p.background.removed.includes(el.origin.key)) p.background.removed.push(el.origin.key)
  })
  const addField = (kind: 'name' | 'id' | 'text' | 'certno') => update((d) => {
    const p = d.template.pages[pi]
    const fam = getDefaultFamily()
    const w = p.width * (kind === 'name' ? 0.6 : 0.4)
    const nameEl = p.elements.find((e) => e.role === 'name')
    const y = kind === 'id' && nameEl ? nameEl.y + nameEl.height + 6 : kind === 'certno' ? p.height - 60 : p.height * (kind === 'name' ? 0.45 : 0.55)
    p.elements.push({
      id: uid(), type: 'text', name: kind === 'name' ? 'Participant Name' : kind === 'id' ? 'ID Number' : kind === 'certno' ? 'Certificate ID' : 'Text', role: kind === 'text' ? 'text' : kind,
      x: (p.width - w) / 2, y, width: w, height: kind === 'name' ? 44 : 22, rotation: 0, opacity: 1, locked: false, visible: true,
      text: kind === 'name' ? '{NAME}' : kind === 'id' ? 'IC No: {ID_NUMBER}' : kind === 'certno' ? 'Certificate ID: {CERTIFICATE_NUMBER}' : 'New text', fontFamily: nameEl?.fontFamily || fam, bold: kind === 'name', italic: false, underline: false,
      fontSize: kind === 'name' ? 30 : 12, color: nameEl?.color || '#1c2333', align: 'center', vAlign: 'middle', lineHeight: 1.2, letterSpacing: 0,
      wrap: false, autoFit: kind !== 'text', minFontSize: 8, bgColor: null, strokeColor: null, strokeWidth: 0, shadow: null, detached: true, origin: null,
    })
  })

  const scale = imgW / page.width
  const selEl = page.elements.find((e) => e.id === sel)
  return (
    <div className="card">
      <div className="card-head">
        <h3>Detected elements</h3>
        <div className="page-tabs">
          {project.template.pages.map((p, i) => <button key={p.id} className={`page-tab ${i === pi ? 'on' : ''}`} onClick={() => { setPi(i); setSel(null) }}>{p.name || `Page ${i + 1}`}</button>)}
        </div>
      </div>
      <div className="row wrap" style={{ marginBottom: 12 }}>
        {hasName ? <span className="badge ok"><CheckCircle2 size={12} /> Participant name field</span> : <span className="badge error">No participant name field</span>}
        {hasId ? <span className="badge ok"><CheckCircle2 size={12} /> ID number field</span> : <span className="badge warn">No ID number field</span>}
        {hasCert ? <span className="badge ok"><CheckCircle2 size={12} /> Certificate ID field</span> : <span className="badge">No certificate ID field</span>}
        {report && <span className="badge">{report.kind === 'scanned' ? 'Scanned / image page' : report.kind === 'mixed' ? 'Text + image page' : 'Native PDF page'}</span>}
        {report && Object.entries(report.counts || {}).map(([k, v]) => <span key={k} className="badge">{String(v)} {k}</span>)}
        <span className="spacer" />
        {!hasName && <button className="btn sm primary" onClick={() => addField('name')}><Plus size={14} /> Add name field</button>}
        <button className="btn sm" onClick={() => addField('id')}><Plus size={14} /> Add ID field</button>
        {!hasCert && <button className="btn sm" onClick={() => addField('certno')}><Plus size={14} /> Add certificate ID field</button>}
        <button className="btn sm" onClick={() => addField('text')}><Type size={14} /> Add text</button>
      </div>
      <div className="split">
        <div>
          <div className="preview-box" ref={(n) => { if (n && Math.abs(n.clientWidth - imgW) > 2) setImgW(n.clientWidth) }}>
            <img src={`/api/projects/${project.id}/template/${page.background.sourcePage}.png?zoom=1.2`} alt="Template page" style={{ visibility: page.background.type === 'source' ? 'visible' : 'hidden', aspectRatio: `${page.width}/${page.height}` }} />
            {page.elements.filter((e) => e.visible !== false).map((e) => {
              const b = e.origin?.bbox ? { x: e.origin.bbox[0], y: e.origin.bbox[1], w: e.origin.bbox[2] - e.origin.bbox[0], h: e.origin.bbox[3] - e.origin.bbox[1] } : { x: e.x, y: e.y, w: e.width, h: e.height }
              const dyn = tokensIn(e.text || e.content).length > 0
              const box = dyn ? { x: e.x, y: e.y, w: e.width, h: e.height } : b
              return <div key={e.id} className={`hl-box ${dyn ? 'dyn' : ''} ${sel === e.id || dyn ? '' : 'faint'}`} title={e.name}
                style={{ left: box.x * scale, top: box.y * scale, width: Math.max(2, box.w * scale), height: Math.max(2, box.h * scale), display: sel && sel !== e.id && !dyn && filter !== 'all' ? 'none' : undefined }} />
            })}
          </div>
          <p className="tiny muted" style={{ marginTop: 6 }}><span className="badge dyn">purple</span> = dynamic participant fields · blue outline = selected element</p>
          {selEl && <ElementSummary el={selEl} />}
        </div>
        <div>
          <div className="row" style={{ marginBottom: 8 }}>
            <div className="seg">
              {(['all', 'text', 'image', 'vector'] as const).map((f) => <button key={f} className={filter === f ? 'on' : ''} onClick={() => setFilter(f)}>{f === 'all' ? 'All' : f === 'vector' ? 'Shapes' : f === 'text' ? 'Text' : 'Images'}</button>)}
            </div>
            <span className="small muted right">{els.length} element(s)</span>
          </div>
          <div className="table-wrap" style={{ maxHeight: 560 }}>
            <table className="tbl">
              <thead><tr><th></th><th>Element</th><th>Type</th><th title="Static or participant-specific">Content</th><th title="Editable object (removed from the original background)">Editable</th><th></th></tr></thead>
              <tbody>
                {els.slice().reverse().map((e) => {
                  const dyn = tokensIn(e.text || e.content).length > 0
                  return (
                    <tr key={e.id} className={sel === e.id ? 'sel' : ''} onClick={() => setSel(e.id)}>
                      <td>{e.type === 'text' ? <Type size={14} /> : e.type === 'image' ? <ImageIcon size={14} /> : <Shapes size={14} />}</td>
                      <td style={{ minWidth: 150 }}>
                        <input className="input" value={e.name} onChange={(ev) => mutate(e.id, (x) => { x.name = ev.target.value })} />
                        {e.type === 'text' && <div className="tiny muted" style={{ paddingLeft: 9, maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{e.text}</div>}
                      </td>
                      <td>
                        <select className="input sm" value={e.role} onChange={(ev) => setRole(e.id, ev.target.value)}>
                          {ROLES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                        </select>
                      </td>
                      <td>
                        {e.type === 'text' ? (
                          <button className={`btn xs ${dyn ? 'active' : ''}`} title={dyn ? 'Participant-specific – click to make static' : e.suggest ? `Make dynamic ({${e.suggest}})` : 'Make dynamic'} onClick={(ev) => { ev.stopPropagation(); toggleDynamic(e) }}>{dyn ? 'Dynamic' : 'Static'}</button>
                        ) : <span className="tiny muted">Static</span>}
                        {e.suggest && !dyn && <div className="tiny muted">could be {'{'}{e.suggest}{'}'}</div>}
                      </td>
                      <td>
                        {e.origin ? (
                          <label className="check small" title={e.origin.detachable === false ? 'Too complex to convert; it stays part of the background' : ''}>
                            <input type="checkbox" checked={!!e.detached} disabled={e.origin.detachable === false || (dyn && e.type === 'text')} onChange={(ev) => setDetached(e, ev.target.checked)} />
                            {e.origin.confidence !== undefined && <span className="tiny muted">{Math.round((e.origin.confidence || 0) * 100)}%</span>}
                          </label>
                        ) : <span className="badge info">new</span>}
                      </td>
                      <td><button className="btn xs icon ghost danger" title="Delete (also removes it from the background)" onClick={(ev) => { ev.stopPropagation(); remove(e) }}><Trash2 size={13} /></button></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="tiny muted" style={{ marginTop: 6 }}>“Editable” elements are rebuilt as separate objects and removed from the original page background. Everything can be fine-tuned visually on the Review &amp; Edit page.</p>
        </div>
      </div>
    </div>
  )
}

function ElementSummary({ el }: { el: Element }) {
  return (
    <div className="callout small" style={{ marginTop: 8 }}>
      <b>{el.name}</b> · {el.type}{el.origin?.method ? ` · found by ${el.origin.method}` : ''}
      {el.type === 'text' && <> · {el.fontFamily} {el.fontSize}pt{el.bold ? ' bold' : ''}{el.origin?.pdfFont ? ` (PDF font: ${el.origin.pdfFont}, ${el.origin.fontMatch})` : ''}</>}
      <br />Position {Math.round(el.x)}, {Math.round(el.y)} · size {Math.round(el.width)} × {Math.round(el.height)} pt{el.rotation ? ` · rotated ${el.rotation}°` : ''}
      {(el.origin?.reason || el.detection?.reason) && <><br />Reason: {el.origin?.reason || el.detection?.reason}</>}
    </div>
  )
}
