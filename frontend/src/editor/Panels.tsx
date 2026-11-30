import { useState } from 'react'
import { AlertTriangle, ArrowDown, ArrowUp, CheckCircle2, Copy, Eye, EyeOff, Hash, Lock, Plus, ShieldCheck, Trash2, Unlock, XCircle } from 'lucide-react'
import { api } from '../api'
import { confirmDialog, patchElement, toast, uid, useStore } from '../store'
import { NumInput, Spinner } from '../components/ui'
import { CertNumberSettings } from '../components/CertNumberSettings'
import type { Element, Page } from '../types'
import { formatCertNumber, isDynamic, normKey, tokensIn } from '../lib/fields'

export function LayersPanel() {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const setUI = useStore((s) => s.setUI)
  const update = useStore((s) => s.update)
  const page = project.template.pages[ui.pageIndex]
  const [showBg, setShowBg] = useState(false)
  const items = page.elements.map((e, i) => ({ e, i })).reverse().filter(({ e }) => showBg || !e.origin || e.detached)
  const move = (i: number, dir: 1 | -1) => update((d) => {
    const els = d.template.pages[ui.pageIndex].elements
    const j = i + dir
    if (j < 0 || j >= els.length) return
    ;[els[i], els[j]] = [els[j], els[i]]
  })
  return (
    <div className="side-section">
      <div className="row" style={{ marginBottom: 8 }}><h4 style={{ margin: 0 }}>Layers (top first)</h4><label className="check tiny right"><input type="checkbox" checked={showBg} onChange={(e) => setShowBg(e.target.checked)} /> show background items</label></div>
      {items.length === 0 && <p className="small muted">No editable elements on this page yet.</p>}
      {items.map(({ e, i }) => (
        <div key={e.id} className={`layer-item ${ui.selectedIds.includes(e.id) ? 'sel' : ''} ${e.origin && !e.detached ? 'bg' : ''}`}
          onClick={(ev) => setUI({ selectedIds: ev.shiftKey ? Array.from(new Set([...ui.selectedIds, e.id])) : [e.id] })}>
          {isDynamic(e) ? <span className="badge dyn" style={{ padding: '0 5px' }}>{'{ }'}</span> : <span className="tiny muted" style={{ width: 26 }}>{e.type.slice(0, 4)}</span>}
          <span className="nm" title={e.name}>{e.name || e.type}{e.groupId ? ' ⛓' : ''}</span>
          <button className="btn xs icon ghost" title={e.visible ? 'Hide' : 'Show'} onClick={(ev) => { ev.stopPropagation(); patchElement(e.id, { visible: !e.visible }) }}>{e.visible ? <Eye size={12} /> : <EyeOff size={12} />}</button>
          <button className="btn xs icon ghost" title={e.locked ? 'Unlock' : 'Lock'} onClick={(ev) => { ev.stopPropagation(); patchElement(e.id, { locked: !e.locked }) }}>{e.locked ? <Lock size={12} /> : <Unlock size={12} />}</button>
          <button className="btn xs icon ghost" title="Move up" onClick={(ev) => { ev.stopPropagation(); move(i, 1) }}><ArrowUp size={12} /></button>
          <button className="btn xs icon ghost" title="Move down" onClick={(ev) => { ev.stopPropagation(); move(i, -1) }}><ArrowDown size={12} /></button>
        </div>
      ))}
    </div>
  )
}

export function PagesPanel() {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const setUI = useStore((s) => s.setUI)
  const update = useStore((s) => s.update)
  const pages = project.template.pages
  const add = () => {
    const ref = pages[ui.pageIndex]
    update((d) => { d.template.pages.splice(ui.pageIndex + 1, 0, { id: uid('pg'), name: `Page ${d.template.pages.length + 1}`, width: ref.width, height: ref.height, background: { type: 'none', sourcePage: 0, color: '#ffffff', removed: [] }, pageMode: 'static', elements: [] }) })
    setUI({ pageIndex: ui.pageIndex + 1, selectedIds: [] })
  }
  const dup = (i: number) => {
    update((d) => {
      const c: Page = JSON.parse(JSON.stringify(d.template.pages[i]))
      c.id = uid('pg'); c.name = `${c.name} copy`
      c.elements.forEach((e) => { e.id = uid() })
      d.template.pages.splice(i + 1, 0, c as any)
    })
    setUI({ pageIndex: i + 1, selectedIds: [] })
  }
  const del = async (i: number) => {
    if (pages.length === 1) return toast.warning('A certificate needs at least one page.')
    if (!(await confirmDialog({ title: 'Delete page', message: `Delete “${pages[i].name}” from every certificate?`, confirmLabel: 'Delete', danger: true }))) return
    update((d) => { d.template.pages.splice(i, 1) })
    setUI({ pageIndex: Math.max(0, Math.min(ui.pageIndex, pages.length - 2)), selectedIds: [] })
  }
  const move = (i: number, dir: 1 | -1) => {
    const j = i + dir
    if (j < 0 || j >= pages.length) return
    update((d) => { const p = d.template.pages; [p[i], p[j]] = [p[j], p[i]] })
    setUI({ pageIndex: j })
  }
  return (
    <div className="side-section">
      <div className="row" style={{ marginBottom: 8 }}><h4 style={{ margin: 0 }}>Pages of one certificate</h4><button className="btn xs right" onClick={add}><Plus size={12} /> Add page</button></div>
      <p className="tiny muted">Every participant gets all these pages, in this order, kept together (e.g. Front then Back).</p>
      {pages.map((p, i) => (
        <div key={p.id} className={`layer-item ${i === ui.pageIndex ? 'sel' : ''}`} onClick={() => setUI({ pageIndex: i, selectedIds: [] })}>
          <span className="badge">{i + 1}</span>
          <span className="nm">{p.name}<span className="tiny muted"> · {Math.round(p.width)}×{Math.round(p.height)} · {p.pageMode === 'blank' ? 'blank' : p.elements.some(isDynamic) ? 'participant' : 'static'}</span></span>
          <button className="btn xs icon ghost" title="Move earlier" onClick={(e) => { e.stopPropagation(); move(i, -1) }}><ArrowUp size={12} /></button>
          <button className="btn xs icon ghost" title="Move later" onClick={(e) => { e.stopPropagation(); move(i, 1) }}><ArrowDown size={12} /></button>
          <button className="btn xs icon ghost" title="Duplicate" onClick={(e) => { e.stopPropagation(); dup(i) }}><Copy size={12} /></button>
          <button className="btn xs icon ghost danger" title="Delete" onClick={(e) => { e.stopPropagation(); del(i) }}><Trash2 size={12} /></button>
        </div>
      ))}
    </div>
  )
}

export function FieldsPanel() {
  const project = useStore((s) => s.project)!
  const update = useStore((s) => s.update)
  const used = new Set(project.template.pages.flatMap((p) => p.elements.flatMap((e) => tokensIn(e.text || e.content))))
  return (
    <>
      <div className="side-section">
        <h4>Event information</h4>
        <p className="tiny muted">These values are the same on every certificate. Use them in text as {'{KEY}'}.</p>
        {project.globals.map((g, i) => (
          <div key={i} className="col" style={{ gap: 3, marginBottom: 10 }}>
            <div className="row">
              <span className="small" style={{ fontWeight: 600 }}>{g.label || g.key}</span>
              <span className={`badge ${used.has(normKey(g.key)) ? 'dyn' : ''}`} style={{ fontSize: 10 }}>{`{${g.key}}`}</span>
              <button className="btn xs icon ghost danger right" title="Remove field" onClick={() => update((d) => { d.globals.splice(i, 1) })}><Trash2 size={12} /></button>
            </div>
            <textarea className="input" rows={g.value.length > 40 ? 2 : 1} value={g.value} placeholder={used.has(normKey(g.key)) ? 'Used on the certificate – enter a value' : 'Value'} onChange={(e) => update((d) => { d.globals[i].value = e.target.value }, { key: `g:${i}` })} />
          </div>
        ))}
        <button className="btn xs" onClick={() => {
          const name = window.prompt('Name of the new field (e.g. Course Code):')
          if (!name) return
          const key = name.trim().toUpperCase().replace(/[^A-Z0-9]+/g, '_').replace(/^_|_$/g, '')
          if (!key) return
          update((d) => { if (!d.globals.some((g) => g.key === key)) d.globals.push({ key, label: name.trim(), value: '' }) })
        }}><Plus size={12} /> Add custom field</button>
      </div>
      <div className="side-section">
        <h4>Certificate ID numbers</h4>
        <CertNumberSettings compact />
        {!used.has('CERTIFICATE_NUMBER') && <span className="tiny muted">Add {'{CERTIFICATE_NUMBER}'} to a text or QR element to print it.</span>}
      </div>
    </>
  )
}

export function QCPanel({ onJump }: { onJump: (index: number, page?: number, elementId?: string) => void }) {
  const project = useStore((s) => s.project)!
  const qc = useStore((s) => s.qc)
  const setQC = useStore((s) => s.setQC)
  const ui = useStore((s) => s.ui)
  const setUI = useStore((s) => s.setUI)
  const [busy, setBusy] = useState(false)
  const [sev, setSev] = useState<'problems' | 'errors' | 'all'>('problems')
  const run = async () => {
    setBusy(true)
    try {
      const r = await api.post(`/api/projects/${project.id}/qc`, { project })
      setQC(r)
      toast[r.summary.review ? 'warning' : 'success'](r.summary.review ? `${r.summary.review} certificate(s) need review` : 'All certificates passed the check')
    } catch (e) { toast.error(e) } finally { setBusy(false) }
  }
  const list = qc?.participants.filter((p) => sev === 'all' ? true : sev === 'errors' ? p.status === 'error' : p.status !== 'ok') || []
  return (
    <div className="side-section">
      <div className="row" style={{ marginBottom: 8 }}><h4 style={{ margin: 0 }}>Quality check</h4><button className="btn sm primary right" onClick={run} disabled={busy}>{busy ? <Spinner size={14} /> : <ShieldCheck size={14} />} Check all</button></div>
      {!qc && <p className="small muted">Checks every certificate for missing data, duplicate IDs, text that does not fit, overlapping text, missing fonts or images and empty pages.</p>}
      {qc && (
        <div className="col">
          <div className="grid2" style={{ gap: 8 }}>
            <div className="stat"><div className="v" style={{ color: 'var(--ok)' }}>{qc.summary.ready}</div><div className="l">ready</div></div>
            <div className="stat"><div className="v" style={{ color: qc.summary.review ? 'var(--warn)' : undefined }}>{qc.summary.review}</div><div className="l">need review</div></div>
          </div>
          <div className="small">
            {qc.summary.duplicateIds > 0 && <div>• {qc.summary.duplicateIds} record(s) with duplicate IDs</div>}
            {qc.summary.overflow > 0 && <div>• {qc.summary.overflow} text overflow(s)</div>}
            {qc.summary.missingFields > 0 && <div>• {qc.summary.missingFields} missing field value(s)</div>}
            <div>• {qc.summary.pagesPerCertificate} page(s) per certificate, kept together per participant</div>
          </div>
          {qc.template.length > 0 && (
            <div className="callout warn small">
              {qc.template.map((t, i) => <div key={i} className="issue">{t.severity === 'error' ? <XCircle size={14} color="var(--err)" /> : <AlertTriangle size={14} color="var(--warn)" />}{t.message}</div>)}
            </div>
          )}
          <div className="row">
            <select className="input sm" value={sev} onChange={(e) => setSev(e.target.value as any)}>
              <option value="problems">Only certificates with problems</option><option value="errors">Only errors</option><option value="all">All certificates</option>
            </select>
            <label className="check tiny"><input type="checkbox" checked={ui.onlyProblems} onChange={(e) => setUI({ onlyProblems: e.target.checked })} /> navigator: problems only</label>
          </div>
          <div style={{ maxHeight: 380, overflow: 'auto' }}>
            {list.length === 0 && <div className="callout ok small"><CheckCircle2 size={14} /> Nothing to review.</div>}
            {list.slice(0, 300).map((p) => (
              <div key={p.uid} className="issue" style={{ cursor: 'pointer', flexDirection: 'column', gap: 2 }} onClick={() => onJump(p.index, p.issues.find((x) => x.page !== undefined)?.page, p.issues.find((x) => x.elementId)?.elementId)}>
                <div className="row"><b>{p.index + 1}. {p.name || '(no name)'}</b><span className={`badge ${p.status} right`}>{p.status === 'error' ? 'Fix' : p.status === 'warning' ? 'Review' : 'OK'}</span></div>
                {p.issues.filter((x) => x.severity !== 'info').slice(0, 4).map((x, i) => <span key={i} className="tiny muted">• {x.message}</span>)}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export type { Element }
