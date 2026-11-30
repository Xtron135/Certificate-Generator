import { useEffect, useState } from 'react'
import { FilePlus2, FolderOpen, History, Library, Sparkles, Trash2 } from 'lucide-react'
import { api } from '../api'
import { confirmDialog, toast, useStore } from '../store'
import { Spinner } from '../components/ui'
import type { Project } from '../types'

export function StartScreen(props: { onOpenLibrary: () => void; onOpenBundle: (f: File) => void }) {
  const [recent, setRecent] = useState<any[] | null>(null)
  const [busy, setBusy] = useState(false)
  const last = localStorage.getItem('cs-last-project')
  const load = () => api.get('/api/projects').then(setRecent).catch((e) => { toast.error(e); setRecent([]) })
  useEffect(() => { load() }, [])

  const open = async (id: string) => {
    try {
      const p = await api.get<Project>(`/api/projects/${id}`)
      useStore.getState().setProject(p)
      if (p.participantsNotSaved) toast.info('Participant data was not autosaved (privacy setting). Please import it again.')
    } catch (e) { toast.error(e) }
  }
  const create = async (sample = false) => {
    setBusy(true)
    try {
      const p = await api.post<Project>('/api/projects', { name: sample ? 'Sample workshop certificate' : 'Untitled certificate' })
      if (sample) {
        const res = await api.post(`/api/projects/${p.id}/sample-template`)
        p.source = res.source
        p.arrangement = res.arrangement
      }
      useStore.getState().setProject(p)
    } catch (e) { toast.error(e) } finally { setBusy(false) }
  }
  const del = async (id: string, name: string) => {
    if (!(await confirmDialog({ title: 'Delete project', message: `Permanently delete "${name}" from this computer?`, confirmLabel: 'Delete', danger: true }))) return
    await api.del(`/api/projects/${id}`)
    load()
  }
  const lastProj = recent?.find((r) => r.id === last)

  return (
    <div className="start">
      <div className="hero">
        <h1>Generate certificates in minutes</h1>
        <p className="muted">Upload a PDF template, add your participants and export print-ready certificates. Everything stays on this computer.</p>
      </div>
      {lastProj && (
        <div className="callout" style={{ marginBottom: 20, display: 'flex', alignItems: 'center', gap: 12 }}>
          <History size={18} /> <span className="grow">Continue where you left off: <b>{lastProj.name}</b> <span className="muted small">(last saved {lastProj.updatedAt?.replace('T', ' ')})</span></span>
          <button className="btn primary sm" onClick={() => open(lastProj.id)}>Resume</button>
        </div>
      )}
      <div className="start-actions">
        <button className="action-card" onClick={() => create(false)} disabled={busy}>
          <FilePlus2 size={26} /><b>New certificate project</b><span className="muted small">Start from your own PDF template.</span>
        </button>
        <button className="action-card" onClick={() => create(true)} disabled={busy}>
          <Sparkles size={26} /><b>Try the sample</b><span className="muted small">Explore the workflow with a ready-made template.</span>
        </button>
        <div className="col" style={{ gap: 16 }}>
          <button className="action-card" onClick={props.onOpenLibrary}><div className="row"><Library size={20} /><b>From template library</b></div></button>
          <button className="action-card" onClick={() => (document.getElementById('open-bundle') as HTMLInputElement)?.click()}><div className="row"><FolderOpen size={20} /><b>Open project file (.certproj)</b></div></button>
        </div>
      </div>
      <div className="card">
        <div className="card-head"><h3>Recent projects</h3><span className="muted small">Saved automatically in the <span className="mono">projects</span> folder of Certificate Studio</span></div>
        {!recent ? <Spinner /> : recent.length === 0 ? <p className="muted">No projects yet.</p> : recent.slice(0, 12).map((r) => (
          <div key={r.id} className="list-item">
            <div className="grow">
              <b style={{ cursor: 'pointer' }} onClick={() => open(r.id)}>{r.name || 'Untitled'}</b>
              <div className="tiny muted">{r.pages} page(s) · {r.participants} participant(s) · {r.updatedAt?.replace('T', ' ')} · folder projects/{r.folder}</div>
            </div>
            <button className="btn sm" onClick={() => open(r.id)}>Open</button>
            <button className="btn sm icon ghost danger" title="Delete" onClick={() => del(r.id, r.name)}><Trash2 size={15} /></button>
          </div>
        ))}
      </div>
    </div>
  )
}
