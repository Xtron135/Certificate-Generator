import { api } from '../api'
import type { FontFamily } from '../types'
import { Measurer, type Metrics } from './textLayout'

let families: FontFamily[] = []
let byName = new Map<string, FontFamily>()
let defaultFamily = 'Open Sans'
const metrics = new Map<string, Metrics>()
const measurers = new Map<string, Measurer>()
const loading = new Map<string, Promise<void>>()
const loaded = new Set<string>()
const listeners = new Set<() => void>()

export const cssFamily = (fid: string) => `cs_${fid}`

export function onFontsChanged(fn: () => void) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}
function emit() {
  listeners.forEach((f) => f())
}

export async function loadFamilies(projectId?: string) {
  const res = await api.get<{ families: FontFamily[]; default: string }>(`/api/fonts${projectId ? `?project=${projectId}` : ''}`)
  families = res.families
  defaultFamily = res.default
  byName = new Map(families.map((f) => [f.family.toLowerCase(), f]))
  emit()
  return families
}

export const getFamilies = () => families
export const getDefaultFamily = () => defaultFamily

/** Same fallback rules as backend fonts.resolve() */
export function resolveFont(family: string | undefined, bold = false, italic = false): { id: string | null; warning?: string } {
  let fam = byName.get((family || '').trim().toLowerCase())
  let warning: string | undefined
  if (!fam) {
    warning = `Font "${family}" is not installed; using ${defaultFamily}.`
    fam = byName.get(defaultFamily.toLowerCase())
    if (!fam) return { id: families[0]?.variants.regular ?? null, warning }
  }
  const key = bold && italic ? 'boldItalic' : bold ? 'bold' : italic ? 'italic' : 'regular'
  let id = fam.variants[key]
  if (!id) {
    id = fam.variants[bold ? 'bold' : italic ? 'italic' : 'regular'] || fam.variants.regular || Object.values(fam.variants)[0]
    if (bold || italic) warning = `"${family}" has no ${key} style; regular style used.`
  }
  return { id, warning }
}

let measureCtx: CanvasRenderingContext2D | null = null

export function ensureFont(fid: string): Promise<void> {
  if (loaded.has(fid)) return Promise.resolve()
  let p = loading.get(fid)
  if (p) return p
  p = (async () => {
    const [m] = await Promise.all([
      api.get<Metrics>(`/api/fonts/metrics/${fid}`),
      (async () => {
        try {
          const ff = new FontFace(cssFamily(fid), `url(/api/fonts/file/${fid})`)
          await ff.load()
          ;(document.fonts as any).add(ff)
        } catch (e) {
          console.warn('font load failed', fid, e)
        }
      })(),
    ])
    metrics.set(fid, m)
    measurers.set(
      fid,
      new Measurer(m, (ch) => {
        if (!measureCtx) measureCtx = document.createElement('canvas').getContext('2d')
        const ctx = measureCtx!
        ctx.font = `100px ${cssFamily(fid)}`
        return ctx.measureText(ch).width / 100
      }),
    )
    loaded.add(fid)
    emit()
  })()
  loading.set(fid, p)
  return p
}

export function getMeasurer(fid: string | null): Measurer | null {
  if (!fid) return null
  const m = measurers.get(fid)
  if (!m) {
    ensureFont(fid)
    return null
  }
  return m
}

export const isLoaded = (fid: string) => loaded.has(fid)
