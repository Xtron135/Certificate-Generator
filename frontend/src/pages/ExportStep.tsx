import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, CheckCircle2, Download, FileArchive, FileText, FolderOpen, Play, RotateCcw, Save, Square, Trash2, XCircle } from 'lucide-react'
import { api } from '../api'
import { toast, useStore } from '../store'
import { Spinner } from '../components/ui'
import type { ExportSettings } from '../types'
import { buildContext, substitute } from '../lib/fields'

interface Job {
  id: string; status: string; done: number; total: number; percent: number; current: string; elapsed: number; eta: number | null
  failed: { index: number; name: string; error: string }[]; warnings: { index: number; name: string; messages: string[] }[]; warningCount: number
  result: null | { path: string; filename: string; folder: string; mode: string; certificates: number; pages: number; size: number; pagesPerCertificate: number; registered: number }
  error: string | null
}

const sanitize = (s: string) => s.normalize('NFC').replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').replace(/\s+/g, '_').replace(/_+/g, '_').replace(/^[._ ]+|[._ ]+$/g, '') || 'certificate'

export function ExportStep() {
  const project = useStore((s) => s.project)!
  const update = useStore((s) => s.update)
  const settingsGlobal = useStore((s) => s.settings)
  const qc = useStore((s) => s.qc)
  const s = project.exportSettings
  const set = (patch: Partial<ExportSettings>) => update((d) => { Object.assign(d.exportSettings, patch) }, { key: `exp:${Object.keys(patch)}` })
  const [job, setJob] = useState<Job | null>(null)
  const [indivQuery, setIndivQuery] = useState('')
  const timer = useRef<number>()
  const parts = project.participants
  const sep = (settingsGlobal?.outputDir || '').includes('\\') ? '\\' : '/'
  const defaultFolder = settingsGlobal?.outputDir ? `${settingsGlobal.outputDir}${sep}${sanitize(project.name || 'Certificates').slice(0, 60)}` : ''

  const indices = useMemo(() => {
    const all = parts.map((_, i) => i)
    switch (s.range) {
      case 'selected': return all.filter((i) => parts[i].selected)
      case 'passed': return qc ? qc.participants.filter((p) => p.status === 'ok').map((p) => p.index) : all.filter((i) => (parts[i].status || 'ok') === 'ok')
      case 'range': { const a = Math.max(1, s.rangeFrom || 1), b = Math.min(parts.length, s.rangeTo || parts.length); return all.filter((i) => i + 1 >= a && i + 1 <= b) }
      case 'individual': { const set_ = new Set(s.individual || []); return all.filter((i) => set_.has(parts[i].uid)) }
      default: return all
    }
  }, [s.range, s.rangeFrom, s.rangeTo, s.individual, parts, qc])

  const exampleNames = useMemo(() => {
    const used = new Map<string, number>()
    return indices.slice(0, 4).map((i) => {
      let b = sanitize(substitute((s.filenamePattern || '{NAME}').replace(/\.pdf$/i, ''), buildContext(project, parts[i], i)))
      const k = b.toLowerCase()
      if (used.has(k)) { used.set(k, used.get(k)! + 1); b = `${b}_${used.get(k)}` } else used.set(k, 1)
      return b + '.pdf'
    })
  }, [indices, s.filenamePattern, parts, project.globals])

  const poll = (id: string) => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(async () => {
      try {
        const j = await api.get<Job>(`/api/jobs/${id}`)
        setJob(j)
        if (j.status === 'running' || j.status === 'queued') poll(id)
        else if (j.status.startsWith('done')) toast.success(`Generated ${j.result?.certificates} certificate(s).`)
        else if (j.status === 'failed') toast.error({ message: j.error || 'Export failed' })
      } catch (e) { toast.error(e) }
    }, 400)
  }
  useEffect(() => () => window.clearTimeout(timer.current), [])

  const start = async (retryOf?: string) => {
    if (!retryOf && !indices.length) return toast.warning('No participants match the selected range.')
    try {
      const j = retryOf ? await api.post<Job>(`/api/jobs/${retryOf}/retry`) : await api.post<Job>(`/api/projects/${project.id}/export`, { project, settings: s, indices })
      setJob(j)
      poll(j.id)
    } catch (e) { toast.error(e) }
  }
  const cancel = async () => { if (job) setJob(await api.post(`/api/jobs/${job.id}/cancel`)) }
  const savePreset = async () => {
    const name = window.prompt('Name for this export preset:')
    if (!name) return
    const cur = await api.get('/api/settings')
    const presets = [...(cur.exportPresets || []), { id: `u${Date.now()}`, name, settings: { mode: s.mode, quality: s.quality, dpi: s.dpi, filenamePattern: s.filenamePattern, pageSize: s.pageSize, orientation: s.orientation, embedFonts: s.embedFonts } }]
    useStore.getState().setSettings(await api.put('/api/settings', { ...cur, exportPresets: presets }))
    toast.success('Preset saved')
  }
  const deletePreset = async (id: string) => {
    const cur = await api.get('/api/settings')
    useStore.getState().setSettings(await api.put('/api/settings', { ...cur, exportPresets: (cur.exportPresets || []).filter((p: any) => p.id !== id) }))
  }
  const running = job && (job.status === 'running' || job.status === 'queued')
  const pagesPer = project.template.pages.length
  const fmtTime = (sec: number | null) => sec === null ? '—' : sec < 10 ? `${sec.toFixed(1)} s` : sec < 60 ? `${Math.round(sec)} s` : `${Math.floor(sec / 60)} min ${Math.round(sec % 60)} s`
  const presets: any[] = settingsGlobal?.exportPresets || []

  return (
    <div>
      <div className="page-wrap">
        <h2>Step 4 · Export certificates</h2>
        <p className="muted small">{parts.length} participant(s) · {pagesPer} page(s) per certificate ({project.template.pages.map((p) => p.name).join(' → ')})</p>
        {!qc && <div className="callout warn small" style={{ marginBottom: 16 }}>Tip: run <b>Check all</b> on the Review page first to catch overflowing names, duplicates and missing data.</div>}
        {qc && qc.summary.review > 0 && <div className="callout warn small" style={{ marginBottom: 16 }}>{qc.summary.review} certificate(s) were flagged for review in the last quality check. Choose “Only certificates that passed the check” to skip them.</div>}
        <div className="grid2">
          <div className="card" style={{ marginTop: 0 }}>
            <h3>Output format</h3>
            <div className="col" style={{ marginTop: 8 }}>
              <label className={`action-card ${s.mode === 'single' ? 'active' : ''}`} style={{ flexDirection: 'row', alignItems: 'center', borderColor: s.mode === 'single' ? 'var(--primary)' : undefined, padding: 14 }}>
                <input type="radio" checked={s.mode === 'single'} onChange={() => set({ mode: 'single' })} /><FileText size={22} />
                <div><b>One combined PDF</b><div className="small muted">All certificates in one file, each participant's pages kept together.</div></div>
              </label>
              <label className="action-card" style={{ flexDirection: 'row', alignItems: 'center', borderColor: s.mode === 'zip' ? 'var(--primary)' : undefined, padding: 14 }}>
                <input type="radio" checked={s.mode === 'zip'} onChange={() => set({ mode: 'zip' })} /><FileArchive size={22} />
                <div><b>Individual PDFs in a ZIP</b><div className="small muted">One complete PDF per participant (all {pagesPer} page(s)).</div></div>
              </label>
              {s.mode === 'zip' && (
                <>
                  <label className="field">File name pattern
                    <input className="input mono" value={s.filenamePattern} onChange={(e) => set({ filenamePattern: e.target.value })} />
                  </label>
                  <div className="row wrap">{['{NAME}', '{NAME}_{ID_NUMBER}', 'Certificate_{NAME}_{ID_NUMBER}', '{CERTIFICATE_NUMBER}_{NAME}', '{INDEX}_{NAME}'].map((p) => <button key={p} className="btn xs" onClick={() => set({ filenamePattern: p })}>{p}</button>)}</div>
                  <div className="small muted">Examples: {exampleNames.map((n) => <div key={n} className="mono tiny">{n}</div>)}</div>
                  <span className="tiny muted">Invalid characters are replaced and duplicate names get _2, _3…</span>
                </>
              )}
              <label className="field">Output file name (optional)<input className="input" placeholder={`Certificates_${project.name}`} value={s.outputName} onChange={(e) => set({ outputName: e.target.value })} /></label>
              <label className="field">Save to folder (leave empty for the default)<input className="input" placeholder={defaultFolder} value={s.outputDir || ''} onChange={(e) => set({ outputDir: e.target.value })} /></label>
            </div>
          </div>
          <div className="card" style={{ marginTop: 0 }}>
            <h3>Which participants</h3>
            <div className="col" style={{ marginTop: 8 }}>
              {([['all', `All participants (${parts.length})`], ['selected', `Selected on the data page (${parts.filter((p) => p.selected).length})`], ['passed', 'Only certificates that passed the check'], ['range', 'A range'], ['individual', 'Choose individually']] as const).map(([k, label]) => (
                <label key={k} className="check"><input type="radio" checked={s.range === k} onChange={() => set({ range: k })} /> {label}</label>
              ))}
              {s.range === 'range' && <div className="row small">From <input className="input sm num" type="number" min={1} value={s.rangeFrom} onChange={(e) => set({ rangeFrom: +e.target.value })} /> to <input className="input sm num" type="number" min={1} value={s.rangeTo || parts.length} onChange={(e) => set({ rangeTo: +e.target.value })} /></div>}
              {s.range === 'individual' && (
                <div className="col">
                  <input className="input sm" placeholder="Filter by name or ID" value={indivQuery} onChange={(e) => setIndivQuery(e.target.value)} />
                  <div style={{ maxHeight: 180, overflow: 'auto', border: '1px solid var(--border)', borderRadius: 6, padding: 6 }}>
                    {parts.filter((p) => !indivQuery || p.name.toLowerCase().includes(indivQuery.toLowerCase()) || p.idNumber.includes(indivQuery)).slice(0, 300).map((p) => (
                      <label key={p.uid} className="check small" style={{ display: 'flex' }}><input type="checkbox" checked={(s.individual || []).includes(p.uid)} onChange={(e) => set({ individual: e.target.checked ? [...(s.individual || []), p.uid] : (s.individual || []).filter((x) => x !== p.uid) })} /> {p.name} <span className="mono muted tiny">{p.idNumber}</span></label>
                    ))}
                  </div>
                </div>
              )}
              <div className="callout small"><b>{indices.length}</b> certificate(s) · <b>{indices.length * pagesPer}</b> PDF page(s) will be generated.</div>
              <h3 style={{ marginTop: 8 }}>Quality & page</h3>
              <div className="prop-grid">
                <label className="field">Image quality
                  <select className="input sm" value={s.quality} onChange={(e) => set({ quality: e.target.value as any })}>
                    <option value="high">High (original images)</option><option value="standard">Standard (200 dpi)</option><option value="small">Smaller file (150 dpi)</option><option value="custom">Custom dpi</option>
                  </select>
                </label>
                {s.quality === 'custom' ? <label className="field">Max image dpi<input className="input sm" type="number" min={72} max={1200} value={s.dpi} onChange={(e) => set({ dpi: +e.target.value })} /></label> : <span />}
                <label className="field">Page size
                  <select className="input sm" value={s.pageSize || 'template'} onChange={(e) => set({ pageSize: e.target.value })}>
                    <option value="template">Same as template</option><option>A4</option><option>A3</option><option>A5</option><option>Letter</option><option>Legal</option>
                  </select>
                </label>
                <label className="field">Orientation
                  <select className="input sm" value={s.orientation || 'auto'} disabled={!s.pageSize || s.pageSize === 'template'} onChange={(e) => set({ orientation: e.target.value })}>
                    <option value="auto">Automatic</option><option value="portrait">Portrait</option><option value="landscape">Landscape</option>
                  </select>
                </label>
              </div>
              <label className="check small"><input type="checkbox" checked={s.embedFonts} onChange={(e) => set({ embedFonts: e.target.checked })} /> Embed fonts (subset) so the PDF looks the same everywhere</label>
              <details className="small"><summary className="muted" style={{ cursor: 'pointer' }}>PDF metadata</summary>
                <div className="col" style={{ marginTop: 6 }}>
                  <input className="input sm" placeholder="Title" value={s.title} onChange={(e) => set({ title: e.target.value })} />
                  <input className="input sm" placeholder="Author / organisation" value={s.author} onChange={(e) => set({ author: e.target.value })} />
                  <input className="input sm" placeholder="Subject" value={s.subject} onChange={(e) => set({ subject: e.target.value })} />
                </div>
              </details>
              <div className="row wrap">
                <span className="small muted">Presets:</span>
                {presets.map((p) => (
                  <span key={p.id} className="row" style={{ gap: 0 }}>
                    <button className="btn xs" onClick={() => set(p.settings)}>{p.name}</button>
                    {!p.builtin && <button className="btn xs icon ghost" title="Delete preset" onClick={() => deletePreset(p.id)}><Trash2 size={11} /></button>}
                  </span>
                ))}
                <button className="btn xs ghost" onClick={savePreset}><Save size={12} /> Save current</button>
              </div>
            </div>
          </div>
        </div>

        <div className="card">
          {!job && (
            <div className="row">
              <div className="grow"><h3>Ready to generate</h3><span className="small muted">Certificates are created on this computer and saved to {s.outputDir || defaultFolder}.</span></div>
              <button className="btn primary lg" onClick={() => start()} disabled={!indices.length}><Play size={18} /> Generate {indices.length} certificate(s)</button>
            </div>
          )}
          {job && running && (
            <div className="col">
              <div className="row"><Spinner /><h3 style={{ margin: 0 }}>Generating certificates…</h3><span className="right small">{job.done} / {job.total}</span></div>
              <div className="progress"><div style={{ width: `${job.percent}%` }} /></div>
              <div className="row small muted"><span>{job.percent}% completed · {job.total - job.done} remaining</span><span>Now: {job.current}</span><span className="right">Time left ≈ {fmtTime(job.eta)}</span></div>
              <button className="btn danger" style={{ alignSelf: 'start' }} onClick={cancel}><Square size={14} /> Cancel</button>
            </div>
          )}
          {job && !running && (
            <div className="col">
              {job.status.startsWith('done') && job.result && (
                <>
                  <div className="row"><CheckCircle2 color="var(--ok)" size={26} /><h3 style={{ margin: 0 }}>{job.status === 'done' ? 'Certificates generated' : 'Finished with some errors'}</h3></div>
                  <div className="grid3">
                    <div className="stat"><div className="v">{job.total}</div><div className="l">participants</div></div>
                    <div className="stat"><div className="v">{job.result.certificates}</div><div className="l">certificates generated</div></div>
                    <div className="stat"><div className="v">{job.result.pages}</div><div className="l">PDF pages ({job.result.pagesPerCertificate} per certificate)</div></div>
                    <div className="stat"><div className="v">{job.result.mode === 'zip' ? 'ZIP' : 'PDF'}</div><div className="l">{(job.result.size / 1024 / 1024).toFixed(2)} MB</div></div>
                    <div className="stat"><div className="v">{fmtTime(job.elapsed)}</div><div className="l">duration</div></div>
                    <div className="stat"><div className="v" style={{ color: job.failed.length ? 'var(--err)' : undefined }}>{job.failed.length}</div><div className="l">failed · {job.warningCount} with warnings</div></div>
                  </div>
                  <div className="small">Saved as <span className="mono">{job.result.path}</span></div>
                  <div className="row wrap">
                    <button className="btn primary" onClick={() => api.post(`/api/jobs/${job.id}/open-folder`).catch(toast.error)}><FolderOpen size={16} /> Open output folder</button>
                    <a className="btn" href={`/api/jobs/${job.id}/download`} download><Download size={16} /> Download</a>
                    <button className="btn" onClick={() => setJob(null)}><RotateCcw size={16} /> Generate again</button>
                    <button className="btn" onClick={() => update((d) => { d.step = 3 }, { history: false })}><ArrowLeft size={16} /> Return to editor</button>
                    {job.failed.length > 0 && <button className="btn danger" onClick={() => start(job.id)}>Retry {job.failed.length} failed</button>}
                  </div>
                </>
              )}
              {job.status === 'cancelled' && <div className="row"><XCircle color="var(--warn)" /><b>Export cancelled.</b> No file was saved. <button className="btn sm right" onClick={() => setJob(null)}>Start again</button></div>}
              {job.status === 'failed' && <div className="row"><XCircle color="var(--err)" /><b>Export failed:</b> {job.error} <button className="btn sm right" onClick={() => setJob(null)}>Try again</button></div>}
              {job.failed.length > 0 && (
                <div className="callout err small"><b>Failed certificates</b>{job.failed.map((f) => <div key={f.index}>• {f.index + 1}. {f.name}: {f.error}</div>)}</div>
              )}
              {job.warnings.length > 0 && (
                <details className="small"><summary style={{ cursor: 'pointer' }}>{job.warningCount} certificate(s) generated with warnings</summary>
                  {job.warnings.slice(0, 200).map((w) => <div key={w.index} className="tiny">• {w.index + 1}. {w.name}: {w.messages.join('; ')}</div>)}
                </details>
              )}
            </div>
          )}
        </div>
      </div>
      <div className="footer-nav">
        <button className="btn" onClick={() => update((d) => { d.step = 3 }, { history: false })}><ArrowLeft size={16} /> Review & edit</button>
      </div>
    </div>
  )
}
