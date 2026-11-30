import { useEffect, useState } from 'react'
import { Award, BookMarked, Check, ChevronDown, FilePlus2, FolderOpen, HelpCircle, Library, Moon, Power, Redo2, Save, ScrollText, Settings, ShieldCheck, Sun, Undo2 } from 'lucide-react'
import { api, downloadBlob } from './api'
import { confirmDialog, toast, useStore } from './store'
import { ConfirmHost, Menu, Toasts } from './components/ui'
import { StartScreen } from './pages/StartScreen'
import { TemplateStep } from './pages/TemplateStep'
import { DataStep } from './pages/DataStep'
import { ReviewStep } from './pages/ReviewStep'
import { ExportStep } from './pages/ExportStep'
import { SettingsModal, LogsModal, LibraryModal, VerifyModal, HelpModal } from './components/Modals'
import { loadFamilies } from './lib/fonts'
import { expectedCertNumbers, templateUsesCertNo } from './lib/fields'
import type { Project } from './types'

const STEPS = ['Template Setup', 'Participant Data', 'Review & Edit', 'Export']

/** Save now and tell the user where the project folder is (projects/<Project name> inside the app folder). */
async function saveWithMessage() {
  const st = useStore.getState()
  if (!st.project) return
  await st.saveNow()
  if (useStore.getState().saveStatus === 'error') return toast.error({ message: 'The project could not be saved.' })
  try {
    const loc = await api.get(`/api/projects/${st.project.id}/location`)
    toast.success(`Project saved in ${loc.relative}`)
  } catch { toast.success('Project saved') }
}

export default function App() {
  const project = useStore((s) => s.project)
  const saveStatus = useStore((s) => s.saveStatus)
  const theme = useStore((s) => s.theme)
  const update = useStore((s) => s.update)
  const past = useStore((s) => s.past.length)
  const future = useStore((s) => s.future.length)
  const [modal, setModal] = useState<null | 'settings' | 'logs' | 'library' | 'verify' | 'help'>(null)
  const [serverDown, setServerDown] = useState(false)
  const [stopped, setStopped] = useState(false)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  useEffect(() => {
    api.get('/api/settings').then((s) => useStore.getState().setSettings(s)).catch(() => {})
    api.get('/api/status').then((s) => useStore.getState().setStatus(s)).catch(() => {})
    loadFamilies().catch(() => {})
    const t = window.setInterval(async () => {
      try {
        await fetch('/api/health', { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error() })
        setServerDown(false)
      } catch {
        setServerDown(true)
      }
    }, 8000)
    return () => window.clearInterval(t)
  }, [])

  // Heartbeat so the local server knows a tab is open; it stops by itself when the last tab closes.
  useEffect(() => {
    const clientId = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
    const beat = () => fetch('/api/heartbeat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ clientId }), keepalive: true }).catch(() => {})
    beat()
    const t = window.setInterval(beat, 10000)
    const onVisible = () => { if (document.visibilityState === 'visible') beat() }
    const onHide = () => {
      const st = useStore.getState()
      if (st.project && st.saveStatus === 'unsaved') {
        const body = JSON.stringify(st.project)
        if (body.length < 60000) fetch(`/api/projects/${st.project.id}?autosave=true`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body, keepalive: true }).catch(() => {})
        else st.saveNow()
      }
      navigator.sendBeacon?.('/api/bye', JSON.stringify({ clientId }))
    }
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('pagehide', onHide)
    return () => { window.clearInterval(t); document.removeEventListener('visibilitychange', onVisible); window.removeEventListener('pagehide', onHide) }
  }, [])

  // Keep certificate IDs sequential (start number … start + participants - 1) when auto-numbering is on.
  useEffect(() => {
    if (!project || !project.certNumber?.autoAssign || !project.participants.length || !templateUsesCertNo(project)) return
    const expected = expectedCertNumbers(project)
    if (project.participants.some((p, i) => p.certNo !== expected[i])) {
      update((d) => { d.participants.forEach((p, i) => { p.certNo = expected[i] }) }, { history: false })
    }
  }, [project?.participants, project?.certNumber, project?.template])

  useEffect(() => {
    if (project) {
      localStorage.setItem('cs-last-project', project.id)
      loadFamilies(project.id).catch(() => {})
    }
  }, [project?.id])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName
      const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (e.target as HTMLElement)?.isContentEditable
      const mod = e.ctrlKey || e.metaKey
      if (mod && e.key.toLowerCase() === 's') {
        e.preventDefault()
        saveWithMessage()
      } else if (!typing && mod && e.key.toLowerCase() === 'z' && !e.shiftKey) {
        e.preventDefault(); useStore.getState().undo()
      } else if (!typing && mod && (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey))) {
        e.preventDefault(); useStore.getState().redo()
      }
    }
    window.addEventListener('keydown', onKey)
    const beforeUnload = (e: BeforeUnloadEvent) => {
      if (useStore.getState().saveStatus === 'unsaved') { useStore.getState().saveNow(); e.preventDefault() }
    }
    window.addEventListener('beforeunload', beforeUnload)
    return () => { window.removeEventListener('keydown', onKey); window.removeEventListener('beforeunload', beforeUnload) }
  }, [])

  const step = project?.step ?? 1
  const canGo = (n: number) => {
    if (!project) return false
    if (n === 1) return true
    if (n === 2 || n === 3) return project.template.pages.length > 0
    return project.template.pages.length > 0 && project.participants.length > 0
  }
  const goStep = (n: number) => canGo(n) && update((d) => { d.step = n }, { history: false })

  const newProject = async () => {
    if (project) await useStore.getState().saveNow()
    const p = await api.post<Project>('/api/projects', {})
    useStore.getState().setProject(p)
  }
  const openBundle = async (f: File) => {
    try {
      await useStore.getState().saveNow()
      const p = await api.upload<Project>('/api/projects/import', f)
      useStore.getState().setProject(p)
      toast.success(`Opened "${p.name}"`)
    } catch (e) { toast.error(e) }
  }
  const saveBundle = async (withData: boolean) => {
    if (!project) return
    await useStore.getState().saveNow()
    try {
      const blob = await api.get<Blob>(`/api/projects/${project.id}/bundle?participants=${withData ? 1 : 0}`)
      downloadBlob(blob, `${(project.name || 'project').replace(/[^\w\- ]+/g, '_')}.certproj`)
      toast.success('Project file downloaded. Keep it to reopen this project later.')
    } catch (e) { toast.error(e) }
  }
  const saveAs = async () => {
    if (!project) return
    const name = window.prompt('Name for the copy:', `${project.name} (copy)`)
    if (!name) return
    try {
      const p = await api.post<Project>(`/api/projects/${project.id}/save-as`, { project, name })
      useStore.getState().setProject(p)
      toast.success(`Saved as "${p.name}"`)
    } catch (e) { toast.error(e) }
  }
  const saveToLibrary = async () => {
    if (!project) return
    const name = window.prompt('Template name for the library:', project.name)
    if (!name) return
    try {
      await useStore.getState().saveNow()
      await api.post('/api/library', { projectId: project.id, project, name })
      toast.success('Template saved to your library (participant data is not included).')
    } catch (e) { toast.error(e) }
  }
  const clearData = async () => {
    if (!project) return
    if (!(await confirmDialog({ title: 'Clear participant data', message: 'Remove all participant names and ID numbers from this project? The template is kept.', confirmLabel: 'Clear data', danger: true }))) return
    update((d) => { d.participants = []; if (d.step > 2) d.step = 2 })
    toast.success('Participant data cleared')
  }
  const deleteProject = async () => {
    if (!project) return
    if (!(await confirmDialog({ title: 'Delete project', message: `Permanently delete "${project.name}" and all its data from this computer?`, confirmLabel: 'Delete', danger: true }))) return
    await api.del(`/api/projects/${project.id}`)
    localStorage.removeItem('cs-last-project')
    useStore.getState().setProject(null)
  }
  const stopServer = async () => {
    if (!(await confirmDialog({ title: 'Stop Certificate Studio', message: 'Your work is saved automatically. Stop the local server now? (It also stops by itself when you close this tab.) You can start it again with the start script.', confirmLabel: 'Stop server', danger: true }))) return
    await useStore.getState().saveNow()
    await api.post('/api/shutdown').catch(() => {})
    setStopped(true)
  }

  if (stopped) {
    return (
      <div className="overlay-block"><div className="box"><Power size={28} /><h3>Certificate Studio has stopped</h3><p className="muted">You can close this tab. Run the start script to open it again.</p></div></div>
    )
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand"><div className="logo"><Award size={18} /></div><span>Certificate Studio</span></div>
        {project && (
          <>
            <input className="project-name" value={project.name} aria-label="Project name"
              onChange={(e) => update((d) => { d.name = e.target.value }, { key: 'name' })} />
            <span className="save-status" title="Your work is saved automatically on this computer">
              {saveStatus === 'saving' ? 'Saving…' : saveStatus === 'unsaved' ? 'Unsaved changes' : saveStatus === 'error' ? '⚠ Save failed' : <><Check size={12} /> Saved</>}
            </span>
          </>
        )}
        {project ? (
          <nav className="stepper" aria-label="Steps">
            {STEPS.map((s, i) => (
              <span key={s} className="row" style={{ gap: 4 }}>
                {i > 0 && <span className="step-sep" />}
                <button className={`step ${step === i + 1 ? 'active' : ''} ${step > i + 1 ? 'done' : ''}`} disabled={!canGo(i + 1)} onClick={() => goStep(i + 1)}>
                  <span className="num">{step > i + 1 ? <Check size={13} /> : i + 1}</span><span className="label">{s}</span>
                </button>
              </span>
            ))}
          </nav>
        ) : <div className="spacer" />}
        <div className="row">
          {project && (
            <>
              <button className="btn ghost icon" title="Undo (Ctrl+Z)" disabled={!past} onClick={() => useStore.getState().undo()}><Undo2 size={17} /></button>
              <button className="btn ghost icon" title="Redo (Ctrl+Y)" disabled={!future} onClick={() => useStore.getState().redo()}><Redo2 size={17} /></button>
            </>
          )}
          <button className="btn ghost icon" title="Toggle dark mode" onClick={() => useStore.getState().setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}</button>
          <Menu trigger={(t) => <button className="btn sm" onClick={t}>Menu <ChevronDown size={14} /></button>}>
            {(close) => (
              <>
                <button onClick={() => { close(); newProject() }}><FilePlus2 size={16} /> New project</button>
                <button onClick={() => { close(); (document.getElementById('open-bundle') as HTMLInputElement)?.click() }}><FolderOpen size={16} /> Open project file…</button>
                {project && <>
                  <button onClick={() => { close(); saveWithMessage() }}><Save size={16} /> Save project <span className="kbd">Ctrl+S</span></button>
                  <button onClick={() => { close(); api.post(`/api/projects/${project.id}/open-folder`).catch(toast.error) }}><FolderOpen size={16} /> Open project folder</button>
                  <button onClick={() => { close(); saveAs() }}><Save size={16} /> Save as copy…</button>
                  <button onClick={() => { close(); saveBundle(true) }}><Save size={16} /> Download project file (.certproj)</button>
                  <button onClick={() => { close(); saveBundle(false) }}><Save size={16} /> Download without participant data</button>
                  <button onClick={() => { close(); saveToLibrary() }}><BookMarked size={16} /> Save template to library</button>
                </>}
                <button onClick={() => { close(); setModal('library') }}><Library size={16} /> Template library…</button>
                <div className="sep" />
                {project && <>
                  <button onClick={() => { close(); clearData() }}>Clear participant data</button>
                  <button onClick={() => { close(); deleteProject() }} style={{ color: 'var(--err)' }}>Delete project</button>
                  <button onClick={() => { close(); useStore.getState().saveNow(); useStore.getState().setProject(null) }}>Close project</button>
                  <div className="sep" />
                </>}
                <button onClick={() => { close(); setModal('verify') }}><ShieldCheck size={16} /> Verify a certificate…</button>
                <button onClick={() => { close(); setModal('settings') }}><Settings size={16} /> Settings…</button>
                <button onClick={() => { close(); setModal('logs') }}><ScrollText size={16} /> Troubleshooting log…</button>
                <button onClick={() => { close(); setModal('help') }}><HelpCircle size={16} /> Help & shortcuts</button>
                <div className="sep" />
                <button onClick={() => { close(); stopServer() }} style={{ color: 'var(--err)' }}><Power size={16} /> Stop server</button>
              </>
            )}
          </Menu>
          <input id="open-bundle" type="file" accept=".certproj,.zip" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) openBundle(f); e.target.value = '' }} />
        </div>
      </header>
      {serverDown && <div className="callout err" style={{ borderRadius: 0, textAlign: 'center' }}>Certificate Studio is not running (it stops automatically when its browser tab is closed). Start it again with the start script — your work was saved.</div>}
      <main className="main" style={step === 3 && project ? { overflow: 'hidden' } : undefined}>
        {!project && <StartScreen onOpenLibrary={() => setModal('library')} onOpenBundle={openBundle} />}
        {project && step === 1 && <TemplateStep />}
        {project && step === 2 && <DataStep />}
        {project && step === 3 && <ReviewStep />}
        {project && step === 4 && <ExportStep />}
      </main>
      {modal === 'settings' && <SettingsModal onClose={() => setModal(null)} />}
      {modal === 'logs' && <LogsModal onClose={() => setModal(null)} />}
      {modal === 'library' && <LibraryModal onClose={() => setModal(null)} />}
      {modal === 'verify' && <VerifyModal onClose={() => setModal(null)} />}
      {modal === 'help' && <HelpModal onClose={() => setModal(null)} />}
      <Toasts />
      <ConfirmHost />
    </div>
  )
}

