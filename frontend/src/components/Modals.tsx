import { useEffect, useState } from 'react'
import { FolderOpen, RefreshCw, Search, Trash2 } from 'lucide-react'
import { api } from '../api'
import { confirmDialog, toast, useStore } from '../store'
import { Modal, Spinner } from './ui'
import type { Project } from '../types'

export function SettingsModal({ onClose }: { onClose: () => void }) {
  const [s, setS] = useState<any>(null)
  const [status, setStatus] = useState<any>(null)
  useEffect(() => {
    api.get('/api/settings').then(setS).catch(toast.error)
    api.get('/api/status').then(setStatus).catch(() => {})
  }, [])
  if (!s) return <Modal title="Settings" onClose={onClose}><Spinner /></Modal>
  const set = (patch: any) => setS({ ...s, ...patch })
  const setAi = (patch: any) => setS({ ...s, ai: { ...s.ai, ...patch } })
  const save = async () => {
    if (s.ai.provider === 'openai_compatible' && !s.ai.cloudConsent) {
      const ok = await confirmDialog({
        title: 'Allow a cloud AI service?',
        message: 'When you use AI parsing with a cloud service, the text you paste (participant names and ID numbers) is sent over the internet to that provider. Certificate Studio will still ask you before every transfer.\n\nOnly enable this if your organisation allows it.',
        confirmLabel: 'I understand, enable', danger: true,
      })
      if (!ok) return
      s.ai.cloudConsent = true
    }
    try {
      const res = await api.put('/api/settings', s)
      useStore.getState().setSettings(res)
      api.get('/api/status').then((x) => useStore.getState().setStatus(x)).catch(() => {})
      toast.success('Settings saved')
      onClose()
    } catch (e) { toast.error(e) }
  }
  const ollama = status?.ai?.ollama
  return (
    <Modal title="Settings" onClose={onClose} size="wide" footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save}>Save settings</button></>}>
      <div className="grid2">
        <div className="col">
          <h4>Output & saving</h4>
          <label className="field">Projects folder (one sub-folder per project)
            <input className="input" value={status?.projectsDir || ''} readOnly />
          </label>
          <label className="field">Export folder (certificates go into a sub-folder named after the project)
            <input className="input" value={s.outputDir} onChange={(e) => set({ outputDir: e.target.value })} />
          </label>
          <button className="btn sm" style={{ alignSelf: 'start' }} onClick={() => api.post('/api/open-output-folder').catch(toast.error)}><FolderOpen size={14} /> Open output folder</button>
          <label className="check"><input type="checkbox" checked={s.autoStop !== false} onChange={(e) => set({ autoStop: e.target.checked })} /> Stop Certificate Studio automatically when its browser tab is closed</label>
          <label className="check"><input type="checkbox" checked={s.autosave} onChange={(e) => set({ autosave: e.target.checked })} /> Autosave projects (recommended)</label>
          <label className="check"><input type="checkbox" checked={s.autosaveParticipants} onChange={(e) => set({ autosaveParticipants: e.target.checked })} /> Include participant data in autosave</label>
          <p className="small muted">If unticked, names and ID numbers are kept only while the app is open (more private, but not recoverable after a crash).</p>
          <h4 style={{ marginTop: 12 }}>Text recognition (OCR)</h4>
          <p className="small">{status?.ocr?.available ? <span className="badge ok">Tesseract found</span> : <span className="badge warn">Not installed</span>} {status?.ocr?.message}</p>
          <label className="field">Tesseract program path (optional)
            <input className="input" placeholder="C:\Program Files\Tesseract-OCR\tesseract.exe" value={s.ocr.tesseractPath} onChange={(e) => set({ ocr: { ...s.ocr, tesseractPath: e.target.value } })} />
          </label>
          <label className="field">OCR languages (e.g. eng+msa)
            <input className="input" value={s.ocr.languages} onChange={(e) => set({ ocr: { ...s.ocr, languages: e.target.value } })} />
          </label>
        </div>
        <div className="col">
          <h4>AI assistance (optional)</h4>
          <p className="small muted">The built-in parser and template analyser work without AI. A local model (Ollama) can help with very messy text. Nothing is sent to the internet unless you choose a cloud service.</p>
          <label className="field">AI provider
            <select className="input" value={s.ai.provider} onChange={(e) => setAi({ provider: e.target.value })}>
              <option value="none">None (built-in rules only)</option>
              <option value="ollama">Local – Ollama on this computer</option>
              <option value="openai_compatible">Cloud – OpenAI-compatible API (sends data online)</option>
            </select>
          </label>
          {s.ai.provider === 'ollama' && (
            <>
              <p className="small">{ollama?.available ? <span className="badge ok">Ollama is running</span> : <span className="badge warn">Ollama not detected</span>} {!ollama?.available && <>Install from <a href="https://ollama.com" target="_blank" rel="noreferrer">ollama.com</a> and run e.g. <span className="kbd">ollama pull llama3.2</span></>}</p>
              <label className="field">Ollama address<input className="input" value={s.ai.ollamaUrl} onChange={(e) => setAi({ ollamaUrl: e.target.value })} /></label>
              <label className="field">Model
                {ollama?.models?.length ? (
                  <select className="input" value={s.ai.ollamaModel} onChange={(e) => setAi({ ollamaModel: e.target.value })}>
                    <option value="">Choose a model…</option>
                    {ollama.models.map((m: string) => <option key={m}>{m}</option>)}
                  </select>
                ) : <input className="input" placeholder="llama3.2" value={s.ai.ollamaModel} onChange={(e) => setAi({ ollamaModel: e.target.value })} />}
              </label>
            </>
          )}
          {s.ai.provider === 'openai_compatible' && (
            <>
              <div className="callout warn small">Participant data you choose to parse with AI will be sent to this service. You will be asked to confirm each time.</div>
              <label className="field">API base URL (https://…/v1)<input className="input" value={s.ai.cloudBaseUrl} onChange={(e) => setAi({ cloudBaseUrl: e.target.value })} /></label>
              <label className="field">API key<input className="input" type="password" value={s.ai.cloudApiKey} onChange={(e) => setAi({ cloudApiKey: e.target.value })} /></label>
              <label className="field">Model<input className="input" value={s.ai.cloudModel} onChange={(e) => setAi({ cloudModel: e.target.value })} /></label>
            </>
          )}
          <h4 style={{ marginTop: 12 }}>Fonts</h4>
          <button className="btn sm" style={{ alignSelf: 'start' }} onClick={() => api.post('/api/fonts/rescan').then(() => toast.success('Fonts rescanned')).catch(toast.error)}><RefreshCw size={14} /> Rescan installed fonts</button>
        </div>
      </div>
    </Modal>
  )
}

export function LogsModal({ onClose }: { onClose: () => void }) {
  const [data, setData] = useState<{ lines: string[]; path?: string } | null>(null)
  const load = () => api.get('/api/logs?lines=400').then(setData).catch(toast.error)
  useEffect(() => { load() }, [])
  return (
    <Modal title="Troubleshooting log" onClose={onClose} size="wide" footer={<><button className="btn" onClick={() => { navigator.clipboard?.writeText((data?.lines || []).join('\n')); toast.success('Copied') }}>Copy</button><button className="btn" onClick={load}><RefreshCw size={14} /> Refresh</button></>}>
      <p className="small muted">Technical details for troubleshooting. Log file: <span className="mono">{data?.path}</span></p>
      <pre className="mono small" style={{ background: 'var(--panel-2)', padding: 12, borderRadius: 8, maxHeight: '60vh', overflow: 'auto', whiteSpace: 'pre-wrap' }}>{data ? data.lines.join('\n') || '(empty)' : 'Loading…'}</pre>
    </Modal>
  )
}

export function LibraryModal({ onClose }: { onClose: () => void }) {
  const [items, setItems] = useState<any[] | null>(null)
  const load = () => api.get('/api/library').then(setItems).catch(toast.error)
  useEffect(() => { load() }, [])
  const use = async (id: string) => {
    try {
      await useStore.getState().saveNow()
      const p = await api.post<Project>(`/api/library/${id}/use`)
      useStore.getState().setProject(p)
      toast.success(`New project from template "${p.name}"`)
      onClose()
    } catch (e) { toast.error(e) }
  }
  const del = async (id: string, name: string) => {
    if (!(await confirmDialog({ title: 'Delete template', message: `Remove "${name}" from the library?`, confirmLabel: 'Delete', danger: true }))) return
    await api.del(`/api/library/${id}`)
    load()
  }
  return (
    <Modal title="Template library" onClose={onClose} size="wide">
      <p className="muted small">Templates you saved for reuse (Menu → Save template to library). Participant data is never stored in the library.</p>
      {!items ? <Spinner /> : items.length === 0 ? <div className="callout">Your library is empty. Open a project and choose Menu → Save template to library.</div> : (
        <div className="thumbs">
          {items.map((t) => (
            <div key={t.id} className="thumb">
              <div className="img" onClick={() => use(t.id)}>{t.hasThumb ? <img src={`/api/library/${t.id}/thumb.png`} alt="" /> : <span className="muted">No preview</span>}</div>
              <b>{t.name}</b>
              <span className="tiny muted">{t.pages} page(s) · saved {t.savedAt?.replace('T', ' ')}</span>
              <div className="row"><button className="btn sm primary grow" onClick={() => use(t.id)}>Use template</button><button className="btn sm icon danger" title="Delete" onClick={() => del(t.id, t.name)}><Trash2 size={14} /></button></div>
            </div>
          ))}
        </div>
      )}
    </Modal>
  )
}

export function VerifyModal({ onClose }: { onClose: () => void }) {
  const [q, setQ] = useState('')
  const [res, setRes] = useState<any[] | null>(null)
  const run = () => api.get(`/api/verify?q=${encodeURIComponent(q)}`).then((r) => setRes(r.results)).catch(toast.error)
  return (
    <Modal title="Verify a certificate" onClose={onClose}>
      <p className="small muted">Look up a certificate number in the local register of certificates generated on this computer.</p>
      <div className="row"><input className="input grow" placeholder="e.g. CERT-2026-0001" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && run()} /><button className="btn primary" onClick={run}><Search size={15} /> Verify</button></div>
      {res && (res.length === 0 ? <div className="callout err" style={{ marginTop: 12 }}>No certificate found with that number.</div> : (
        <div className="col" style={{ marginTop: 12 }}>
          {res.map((r, i) => (
            <div key={i} className="callout ok">
              <b>✔ {r.certNo}</b> — {r.name}<br />
              <span className="small">ID: {r.idMasked} · {r.course} {r.date && `· ${r.date}`} · issued {r.issuedAt?.replace('T', ' ')}</span>
            </div>
          ))}
        </div>
      ))}
    </Modal>
  )
}

export function HelpModal({ onClose }: { onClose: () => void }) {
  const rows: [string, string][] = [
    ['Ctrl+S', 'Save project'], ['Ctrl+Z / Ctrl+Y', 'Undo / Redo'], ['Delete', 'Delete selected element'], ['Ctrl+C / Ctrl+V', 'Copy / paste'],
    ['Ctrl+D', 'Duplicate'], ['Ctrl+G / Ctrl+Shift+G', 'Group / ungroup'], ['Ctrl+A', 'Select all on page'], ['Arrow keys', 'Nudge 1 pt (Shift: 10 pt)'],
    ['Ctrl + mouse wheel', 'Zoom'], ['Space + drag', 'Pan the canvas'], ['0', 'Fit page to screen'], ['Page Up / Page Down', 'Previous / next participant'], ['Esc', 'Deselect'],
  ]
  return (
    <Modal title="Help & keyboard shortcuts" onClose={onClose}>
      <ol className="small" style={{ paddingLeft: 18, lineHeight: 1.6 }}>
        <li><b>Template Setup</b> – upload your certificate PDF, choose its pages and let the analyser find the name/ID fields.</li>
        <li><b>Participant Data</b> – paste names & IDs or import CSV / Excel / Google Sheets.</li>
        <li><b>Review & Edit</b> – adjust the layout, preview each participant and run the quality check.</li>
        <li><b>Export</b> – one combined PDF or a ZIP with one PDF per participant.</li>
      </ol>
      <table className="tbl"><tbody>{rows.map(([k, v]) => <tr key={k}><td><span className="kbd">{k}</span></td><td>{v}</td></tr>)}</tbody></table>
      <p className="small muted" style={{ marginTop: 10 }}>See docs/USER_MANUAL.md and docs/TROUBLESHOOTING.md in the application folder for more.</p>
    </Modal>
  )
}
