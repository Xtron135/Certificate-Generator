import { useEffect, useState } from 'react'
import { Hash } from 'lucide-react'
import { confirmDialog, toast, useStore } from '../store'
import { NumInput } from './ui'
import { expectedCertNumbers, formatCertNumber, parseFirstCertId } from '../lib/fields'

/** Certificate ID numbering: first ID -> sequential IDs for every participant in list order. */
export function CertNumberSettings({ compact = false }: { compact?: boolean }) {
  const project = useStore((s) => s.project)!
  const update = useStore((s) => s.update)
  const cn = project.certNumber
  const n = project.participants.length
  const first = formatCertNumber(cn.format, cn.start, cn.digits, cn.year, cn.prefix)
  const last = formatCertNumber(cn.format, cn.start + Math.max(0, n - 1), cn.digits, cn.year, cn.prefix)
  const [firstTxt, setFirstTxt] = useState(first)
  const [err, setErr] = useState('')
  useEffect(() => setFirstTxt(first), [first])

  const commitFirst = (v: string) => {
    const parsed = parseFirstCertId(v)
    if (!parsed) { setErr('The ID must end with a number, e.g. CERT-2026-0001'); return }
    setErr('')
    update((d) => { Object.assign(d.certNumber, parsed, { prefix: '', enabled: true }) })
  }
  const setStart = (v: number) => update((d) => { d.certNumber.start = Math.max(0, Math.round(v)); d.certNumber.enabled = true })
  const apply = async () => {
    const expected = expectedCertNumbers(project)
    const differing = project.participants.filter((p, i) => p.certNo && p.certNo !== expected[i]).length
    if (differing && !(await confirmDialog({ title: 'Renumber certificates', message: `${differing} participant(s) already have a different certificate ID. Replace all IDs with ${first} … ${last}?`, confirmLabel: 'Renumber' }))) return
    update((d) => { d.certNumber.enabled = true; d.participants.forEach((p, i) => { p.certNo = expected[i] }) })
    toast.success(`Certificate IDs ${first} … ${last} assigned to ${n} participant(s).`)
  }

  return (
    <div className="col">
      <div className={compact ? 'col' : 'row wrap'} style={{ gap: 12, alignItems: compact ? undefined : 'flex-end' }}>
        <label className="field">First certificate ID
          <input className="input mono" style={{ width: compact ? '100%' : 220 }} value={firstTxt}
            onChange={(e) => setFirstTxt(e.target.value)} onBlur={() => commitFirst(firstTxt)}
            onKeyDown={(e) => { if (e.key === 'Enter') commitFirst(firstTxt) }} />
        </label>
        <label className="field">Start number
          <NumInput value={cn.start} min={0} onChange={setStart} className="num" />
        </label>
        <label className="field">Digits
          <NumInput value={cn.digits} min={1} max={10} onChange={(v) => update((d) => { d.certNumber.digits = Math.round(v) })} className="num" />
        </label>
      </div>
      {err && <span className="small" style={{ color: 'var(--err)' }}>{err}</span>}
      <div className="callout small">
        {n ? <><b>{n}</b> participant(s) → <span className="mono">{first}</span> to <span className="mono">{last}</span> (in list order)</>
          : <>The first participant will get <span className="mono">{first}</span>.</>}
      </div>
      <label className="check small"><input type="checkbox" checked={!!cn.autoAssign} onChange={(e) => update((d) => { d.certNumber.autoAssign = e.target.checked; d.certNumber.enabled = true })} />
        Number participants automatically (keeps IDs in sequence when you add, remove or reorder people)</label>
      {!cn.autoAssign && <button className="btn sm primary" style={{ alignSelf: 'start' }} disabled={!n} onClick={apply}><Hash size={14} /> Apply to {n} participant(s)</button>}
      <details className="small">
        <summary className="muted" style={{ cursor: 'pointer' }}>Advanced pattern</summary>
        <div className="col" style={{ marginTop: 6 }}>
          <input className="input sm mono" value={cn.format} onChange={(e) => update((d) => { d.certNumber.format = e.target.value }, { key: 'cnf' })} />
          <span className="tiny muted">{'{SEQ}'} = running number, {'{YYYY}'} / {'{YY}'} = year ({cn.year}), {'{PREFIX}'} = prefix. Example: CYTRON-WS-{'{YYYY}'}-{'{SEQ}'}</span>
          <div className="row small">Year <NumInput value={cn.year} min={1900} max={2200} className="num" onChange={(v) => update((d) => { d.certNumber.year = v })} />
            Prefix <input className="input sm" style={{ width: 100 }} value={cn.prefix} onChange={(e) => update((d) => { d.certNumber.prefix = e.target.value }, { key: 'cnp' })} /></div>
        </div>
      </details>
    </div>
  )
}
