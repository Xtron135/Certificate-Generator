import type { Element, Participant, Project } from '../types'

export const TOKEN_RE = /\{([A-Za-z][A-Za-z0-9_ ]{0,40})\}/g

const ALIASES: Record<string, string> = {
  PARTICIPANT_NAME: 'NAME', FULL_NAME: 'NAME', NAMA: 'NAME', STUDENT_NAME: 'NAME', RECIPIENT: 'NAME',
  IC_NUMBER: 'ID_NUMBER', IC: 'ID_NUMBER', NRIC: 'ID_NUMBER', MYKAD: 'ID_NUMBER', ID: 'ID_NUMBER', IC_NO: 'ID_NUMBER',
  NO_KP: 'ID_NUMBER', PASSPORT: 'ID_NUMBER',
  CERT_NO: 'CERTIFICATE_NUMBER', CERTIFICATE_NO: 'CERTIFICATE_NUMBER', CERT_NUMBER: 'CERTIFICATE_NUMBER',
  SERIAL: 'CERTIFICATE_NUMBER', CERT_ID: 'CERTIFICATE_NUMBER',
  COURSE: 'COURSE_NAME', WORKSHOP: 'COURSE_NAME', PROGRAM: 'COURSE_NAME', PROGRAMME: 'COURSE_NAME', EVENT: 'COURSE_NAME',
  TRAINING: 'COURSE_NAME', TARIKH: 'DATE', LOCATION: 'VENUE', TEMPAT: 'VENUE', SPEAKER: 'TRAINER', INSTRUCTOR: 'TRAINER',
}

export const normKey = (k: string) => {
  const u = k.trim().replace(/\s+/g, '_').toUpperCase()
  return ALIASES[u] || u
}

export function tokensIn(text?: string | null): string[] {
  if (!text) return []
  return Array.from(text.matchAll(TOKEN_RE)).map((m) => normKey(m[1]))
}

export function buildContext(project: Project, p: Participant | null, index: number): Record<string, string> {
  const ctx: Record<string, string> = {}
  for (const g of project.globals || []) {
    const k = normKey(g.key || '')
    if (k) ctx[k] = String(g.value ?? '')
  }
  if (p) {
    for (const [k, v] of Object.entries(p.extra || {})) ctx[normKey(k)] = v == null ? '' : String(v)
    ctx.NAME = p.name || ''
    ctx.ID_NUMBER = p.idNumber || ''
    ctx.CERTIFICATE_NUMBER = p.certNo || ''
  }
  ctx.INDEX = String(index + 1)
  return ctx
}

export function substitute(text: string | undefined, ctx: Record<string, string>, missing?: string[]): string {
  if (!text) return ''
  return text.replace(TOKEN_RE, (_m, key: string) => {
    const k = normKey(key)
    if (k in ctx) {
      if (ctx[k] === '' && missing) missing.push(k)
      return ctx[k]
    }
    missing?.push(k)
    return ''
  })
}

export function isDynamic(el: Element): boolean {
  if (el.type === 'text') return tokensIn(el.text).length > 0
  if (el.type === 'qr' || el.type === 'barcode') return tokensIn(el.content).length > 0
  return false
}

export function formatCertNumber(fmt: string, seq: number, digits: number, year?: number, prefix = ''): string {
  const y = year || new Date().getFullYear()
  const s = String(seq).padStart(Math.max(1, digits || 1), '0')
  return (fmt || '{PREFIX}{SEQ}')
    .replaceAll('{YYYY}', String(y))
    .replaceAll('{YY}', String(y).slice(-2))
    .replaceAll('{SEQ}', s)
    .replaceAll('{PREFIX}', prefix || '')
}

export const STANDARD_FIELDS = [
  { key: 'NAME', label: 'Participant name' },
  { key: 'ID_NUMBER', label: 'ID / IC number' },
  { key: 'CERTIFICATE_NUMBER', label: 'Certificate number' },
  { key: 'INDEX', label: 'Running number (1, 2, 3…)' },
]

export function availableFields(project: Project): { key: string; label: string }[] {
  const out = [...STANDARD_FIELDS]
  for (const g of project.globals) out.push({ key: normKey(g.key), label: g.label || g.key })
  const extra = new Set<string>()
  for (const p of project.participants.slice(0, 200)) for (const k of Object.keys(p.extra || {})) extra.add(k)
  for (const k of extra) out.push({ key: normKey(k), label: `${k} (from data)` })
  const seen = new Set<string>()
  return out.filter((f) => (seen.has(f.key) ? false : (seen.add(f.key), true)))
}

/** "CERT-2026-0042" -> { format: "CERT-2026-{SEQ}", start: 42, digits: 4 } */
export function parseFirstCertId(v: string): { format: string; start: number; digits: number } | null {
  const m = (v || '').trim().match(/^(.*?)(\d+)(\D*)$/)
  if (!m) return null
  return { format: `${m[1]}{SEQ}${m[3]}`, start: parseInt(m[2], 10), digits: m[2].length }
}

export function templateUsesCertNo(project: Project): boolean {
  return project.template.pages.some((p) => p.elements.some((e) => (!e.origin || e.detached) && tokensIn(e.text || e.content).includes('CERTIFICATE_NUMBER')))
}

export function expectedCertNumbers(project: Project): string[] {
  const cn = project.certNumber
  return project.participants.map((_, i) => formatCertNumber(cn.format, cn.start + i, cn.digits, cn.year, cn.prefix))
}
