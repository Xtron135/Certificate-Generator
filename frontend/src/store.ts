import { create } from 'zustand'
import { produce, type Draft } from 'immer'
import { api } from './api'
import type { Element, Page, Project, QCResult } from './types'

export type Tool = 'select' | 'hand' | 'text' | 'rect' | 'roundrect' | 'ellipse' | 'line' | 'arrow' | 'polygon'

interface UIState {
  selectedIds: string[]
  pageIndex: number
  participantIndex: number
  zoom: number
  showGrid: boolean
  snap: boolean
  gridSize: number
  showRulers: boolean
  showDetected: boolean
  showTokens: boolean
  overrideMode: boolean
  tool: Tool
  onlyProblems: boolean
}

interface State {
  project: Project | null
  past: Project[]
  future: Project[]
  lastKey: string | null
  lastTime: number
  saveStatus: 'saved' | 'saving' | 'unsaved' | 'error' | 'idle'
  ui: UIState
  qc: QCResult | null
  settings: any
  status: any
  theme: 'light' | 'dark'
  setProject: (p: Project | null) => void
  update: (fn: (d: Draft<Project>) => void, opts?: { history?: boolean; key?: string }) => void
  undo: () => void
  redo: () => void
  setUI: (patch: Partial<UIState>) => void
  setQC: (q: QCResult | null) => void
  setSettings: (s: any) => void
  setStatus: (s: any) => void
  setTheme: (t: 'light' | 'dark') => void
  saveNow: () => Promise<void>
}

const HISTORY_LIMIT = 150

export const useStore = create<State>((set, get) => ({
  project: null,
  past: [],
  future: [],
  lastKey: null,
  lastTime: 0,
  saveStatus: 'idle',
  qc: null,
  settings: null,
  status: null,
  theme: (localStorage.getItem('cs-theme') as 'light' | 'dark') || 'light',
  ui: {
    selectedIds: [], pageIndex: 0, participantIndex: 0, zoom: 1, showGrid: false, snap: true, gridSize: 10,
    showRulers: true, showDetected: true, showTokens: false, overrideMode: false, tool: 'select', onlyProblems: false,
  },
  setProject: (p) => set({ project: p, past: [], future: [], saveStatus: 'saved', qc: null, ui: { ...get().ui, selectedIds: [], pageIndex: 0, participantIndex: 0 } }),
  update: (fn, opts = {}) => {
    const cur = get().project
    if (!cur) return
    const next = produce(cur, fn)
    if (next === cur) return
    const history = opts.history !== false
    const now = Date.now()
    let past = get().past
    if (history) {
      const coalesce = opts.key && opts.key === get().lastKey && now - get().lastTime < 1200
      if (!coalesce) past = [...past.slice(-HISTORY_LIMIT + 1), cur]
    }
    set({ project: next, past, future: history ? [] : get().future, lastKey: opts.key ?? null, lastTime: now, saveStatus: 'unsaved' })
    scheduleSave()
  },
  undo: () => {
    const { past, project, future } = get()
    if (!past.length || !project) return
    const prev = past[past.length - 1]
    set({ project: prev, past: past.slice(0, -1), future: [project, ...future], lastKey: null, saveStatus: 'unsaved' })
    scheduleSave()
  },
  redo: () => {
    const { past, project, future } = get()
    if (!future.length || !project) return
    const nxt = future[0]
    set({ project: nxt, past: [...past, project], future: future.slice(1), lastKey: null, saveStatus: 'unsaved' })
    scheduleSave()
  },
  setUI: (patch) => set({ ui: { ...get().ui, ...patch } }),
  setQC: (q) => set({ qc: q }),
  setSettings: (s) => set({ settings: s }),
  setStatus: (s) => set({ status: s }),
  setTheme: (t) => {
    localStorage.setItem('cs-theme', t)
    document.documentElement.dataset.theme = t
    set({ theme: t })
  },
  saveNow: async () => {
    const p = get().project
    if (!p) return
    set({ saveStatus: 'saving' })
    try {
      await api.put(`/api/projects/${p.id}?autosave=true`, p)
      if (get().project === p) set({ saveStatus: 'saved' })
      else set({ saveStatus: 'unsaved' })
    } catch {
      set({ saveStatus: 'error' })
    }
  },
}))

let saveTimer: number | undefined
function scheduleSave() {
  const s = useStore.getState()
  if (s.settings && s.settings.autosave === false) return
  window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => useStore.getState().saveNow(), 1500)
}

// --------------------------------------------------------------------------- helpers
export const currentPage = (s: State): Page | null => s.project?.template.pages[s.ui.pageIndex] ?? null

export function findElement(p: Project, id: string): { page: number; index: number; el: Element } | null {
  for (let pi = 0; pi < p.template.pages.length; pi++) {
    const idx = p.template.pages[pi].elements.findIndex((e) => e.id === id)
    if (idx >= 0) return { page: pi, index: idx, el: p.template.pages[pi].elements[idx] }
  }
  return null
}

/** Merge participant override (if any) into an element. */
export function effective(el: Element, project: Project, participantIndex: number): Element {
  const p = project.participants[participantIndex]
  const ov = p?.overrides?.[el.id]
  return ov ? ({ ...el, ...ov } as Element) : el
}

/**
 * Update element properties. In override mode the change is stored only for the current participant.
 */
export function patchElement(id: string, patch: Partial<Element>, key?: string) {
  const st = useStore.getState()
  const { overrideMode, participantIndex } = st.ui
  st.update((d) => {
    if (overrideMode && d.participants[participantIndex]) {
      const p = d.participants[participantIndex]
      p.overrides = p.overrides || {}
      p.overrides[id] = { ...(p.overrides[id] || {}), ...patch } as any
      return
    }
    for (const pg of d.template.pages) {
      const el = pg.elements.find((e) => e.id === id)
      if (el) {
        Object.assign(el, patch)
        return
      }
    }
  }, { key: key ?? `patch:${id}:${Object.keys(patch).join(',')}` })
}

export function patchElements(patches: { id: string; patch: Partial<Element> }[]) {
  const st = useStore.getState()
  const { overrideMode, participantIndex } = st.ui
  st.update((d) => {
    for (const { id, patch } of patches) {
      if (overrideMode && d.participants[participantIndex]) {
        const p = d.participants[participantIndex]
        p.overrides = p.overrides || {}
        p.overrides[id] = { ...(p.overrides[id] || {}), ...patch } as any
        continue
      }
      for (const pg of d.template.pages) {
        const el = pg.elements.find((e) => e.id === id)
        if (el) Object.assign(el, patch)
      }
    }
  })
}

let counter = 0
export const uid = (prefix = 'e') => `${prefix}${Date.now().toString(36)}${(counter++).toString(36)}${Math.random().toString(36).slice(2, 6)}`

// --------------------------------------------------------------------------- toasts
export interface Toast { id: number; kind: 'info' | 'success' | 'error' | 'warning'; message: string; detail?: string }
interface ToastState { toasts: Toast[]; push: (t: Omit<Toast, 'id'>) => void; remove: (id: number) => void }
let tid = 0
export const useToasts = create<ToastState>((set, get) => ({
  toasts: [],
  push: (t) => {
    const id = ++tid
    set({ toasts: [...get().toasts, { ...t, id }] })
    window.setTimeout(() => get().remove(id), t.kind === 'error' ? 9000 : 4000)
  },
  remove: (id) => set({ toasts: get().toasts.filter((x) => x.id !== id) }),
}))

export const toast = {
  info: (m: string) => useToasts.getState().push({ kind: 'info', message: m }),
  success: (m: string) => useToasts.getState().push({ kind: 'success', message: m }),
  warning: (m: string) => useToasts.getState().push({ kind: 'warning', message: m }),
  error: (e: unknown) => {
    const err = e as any
    useToasts.getState().push({ kind: 'error', message: err?.message || String(e), detail: err?.detail })
  },
}

// --------------------------------------------------------------------------- confirm dialog
interface ConfirmState {
  open: boolean; title: string; message: string; confirmLabel: string; danger: boolean
  resolve?: (v: boolean) => void
  ask: (o: { title: string; message: string; confirmLabel?: string; danger?: boolean }) => Promise<boolean>
  close: (v: boolean) => void
}
export const useConfirm = create<ConfirmState>((set, get) => ({
  open: false, title: '', message: '', confirmLabel: 'OK', danger: false,
  ask: (o) => new Promise<boolean>((resolve) => set({ open: true, title: o.title, message: o.message, confirmLabel: o.confirmLabel || 'OK', danger: !!o.danger, resolve })),
  close: (v) => { get().resolve?.(v); set({ open: false, resolve: undefined }) },
}))
export const confirmDialog = (o: { title: string; message: string; confirmLabel?: string; danger?: boolean }) => useConfirm.getState().ask(o)
