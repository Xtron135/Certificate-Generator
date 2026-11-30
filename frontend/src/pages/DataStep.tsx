import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ClipboardPaste, Copy, FileSpreadsheet, Hash, Link2, ListChecks, Plus, Search, Sparkles, Trash2, Wand2, X } from 'lucide-react'
import { CertNumberSettings } from '../components/CertNumberSettings'
import { templateUsesCertNo } from '../lib/fields'
import { api } from '../api'
import { confirmDialog, toast, uid, useStore } from '../store'
import { BlockingOverlay, FileButton, StatusBadge } from '../components/ui'
import type { Participant } from '../types'

const FLAG_TEXT: Record<string, string> = {
  missing_name: 'Name is missing', missing_id: 'ID number is missing', id_not_12_digits: 'ID is not 12 digits – kept as entered',
  possible_lost_leading_zero: '11 digits – a spreadsheet may have dropped a leading zero', id_unrecognised_format: 'Not a Malaysian IC – kept as entered',
  id_pattern_mismatch: 'Does not match the custom ID pattern', ic_unusual_date: 'IC birth-date part looks unusual', duplicate_id: 'Duplicate ID number',
  duplicate_name: 'Duplicate name', duplicate_record: 'Duplicate record (same name and ID)', long_name: 'Very long name',
  unexpected_chars: 'Unexpected characters in name', low_confidence: 'Parsed with low confidence – please check',
}
const PAGE_SIZE = 100

interface SheetResult { source: string; sheets: { name: string; header: string[]; rows: string[][]; rowCount: number; mapping: Record<string, string> }[] }

export function DataStep() {
  const project = useStore((s) => s.project)!
  const update = useStore((s) => s.update)
  const settings = useStore((s) => s.settings)
  const [tab, setTab] = useState<'text' | 'file' | 'google'>('text')
  const [text, setText] = useState('')
  const [mergeMode, setMergeMode] = useState<'replace' | 'append'>('replace')
  const [unparsed, setUnparsed] = useState<string[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [sheet, setSheet] = useState<SheetResult | null>(null)
  const [sheetIdx, setSheetIdx] = useState(0)
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [gurl, setGurl] = useState('')
  const [q, setQ] = useState('')
  const [pageNo, setPageNo] = useState(0)
  const [statusFilter, setStatusFilter] = useState<'all' | 'ok' | 'warning' | 'error'>('all')
  const opts = project.dataOptions
  const usesCertNo = templateUsesCertNo(project)
  const certLabel = useMemo(() => {
    for (const p of project.template.pages) for (const e of p.elements) {
      const t = e.text || ''
      if (t.includes('{CERTIFICATE_NUMBER}')) {
        const lab = t.replace('{CERTIFICATE_NUMBER}', '').trim()
        if (lab) return lab
        const near = p.elements.find((x) => x.role === 'label' && x.type === 'text' && Math.abs(x.y - e.y) < 30 && /cert|serial|sijil|regist|record|credential|refer/i.test(x.text || ''))
        if (near) return near.text
      }
    }
    return ''
  }, [project.template])
  const parts = project.participants

  const validate = async (recs?: Participant[]) => {
    const list = recs ?? useStore.getState().project!.participants
    try {
      const res = await api.post('/api/participants/validate', { records: list, options: opts })
      update((d) => {
        const byUid = new Map((res.records as Participant[]).map((r) => [r.uid, r]))
        d.participants.forEach((p) => { const r = byUid.get(p.uid); if (r) { p.flags = r.flags; p.status = r.status } })
      }, { history: false })
    } catch (e) { toast.error(e) }
  }
  const vTimer = useRef<number>()
  const validateSoon = () => { window.clearTimeout(vTimer.current); vTimer.current = window.setTimeout(() => validate(), 600) }

  const applyRecords = async (records: Participant[], label: string) => {
    if (mergeMode === 'replace' && parts.length && !(await confirmDialog({ title: 'Replace participants?', message: `Replace the ${parts.length} existing participant(s) with ${records.length} new record(s)? (Choose “Add to list” to keep them.)`, confirmLabel: 'Replace' }))) return
    const next = mergeMode === 'append' ? [...parts, ...records] : records
    update((d) => { d.participants = next as any })
    await validate(next)
    toast.success(`${records.length} participant(s) ${label}.`)
    setPageNo(0)
  }

  const parse = async () => {
    if (!text.trim()) return toast.warning('Paste some names and ID numbers first.')
    setBusy('Parsing participant data…')
    try {
      const res = await api.post('/api/participants/parse', { text, options: opts })
      setUnparsed(res.unparsed || [])
      res.warnings?.forEach((w: string) => toast.warning(w))
      if (!res.records.length) toast.warning('No participants were recognised. Check the format or try the AI parser.')
      else await applyRecords(res.records, 'parsed')
    } catch (e) { toast.error(e) } finally { setBusy(null) }
  }
  const aiParse = async () => {
    if (!text.trim()) return toast.warning('Paste some text first.')
    let cloudConfirmed = false
    if (settings?.ai?.provider === 'openai_compatible') {
      cloudConfirmed = await confirmDialog({ title: 'Send data to cloud AI?', message: 'The text below, including names and ID numbers, will be sent over the internet to your configured AI service. Continue?', confirmLabel: 'Send', danger: true })
      if (!cloudConfirmed) return
    }
    setBusy('Asking the AI model… this can take a little while')
    try {
      const res = await api.post('/api/participants/ai-parse', { text, options: opts, cloudConfirmed })
      await applyRecords(res.records, 'parsed by AI')
    } catch (e) { toast.error(e) } finally { setBusy(null) }
  }

  const loadSheet = (res: SheetResult) => {
    setSheet(res)
    setSheetIdx(0)
    setMapping(res.sheets[0]?.mapping || {})
  }
  const uploadFile = async (f: File) => {
    setBusy('Reading spreadsheet…')
    try { loadSheet(await api.upload('/api/participants/import', f)) } catch (e) { toast.error(e) } finally { setBusy(null) }
  }
  const fetchGoogle = async () => {
    setBusy('Downloading Google Sheet…')
    try { loadSheet(await api.post('/api/participants/gsheet', { url: gurl })) } catch (e) { toast.error(e) } finally { setBusy(null) }
  }
  const importMapped = async () => {
    if (!sheet) return
    const s = sheet.sheets[sheetIdx]
    if (!Object.values(mapping).includes('name')) return toast.warning('Map one column to “Participant name”.')
    setBusy('Importing…')
    try {
      const res = await api.post('/api/participants/from-mapping', { rows: s.rows, header: s.header, mapping, options: opts })
      if (Object.values(mapping).includes('certNo') && project.certNumber.autoAssign) {
        update((dd) => { dd.certNumber.autoAssign = false }, { history: false })
        toast.info('Certificate IDs were taken from your spreadsheet, so automatic numbering was turned off.')
      }
      await applyRecords(res.records, 'imported')
      setSheet(null)
    } catch (e) { toast.error(e) } finally { setBusy(null) }
  }

  const reformat = async (newOpts: typeof opts) => {
    update((d) => { d.dataOptions = newOpts as any })
    if (!parts.length) return
    try {
      const res = await api.post('/api/participants/normalize', { records: parts, options: newOpts })
      update((d) => { d.participants = res.records })
    } catch (e) { toast.error(e) }
  }

  const edit = (uidv: string, patch: Partial<Participant>) => {
    update((d) => { const p = d.participants.find((x) => x.uid === uidv); if (p) Object.assign(p, patch) }, { key: `p:${uidv}:${Object.keys(patch)}` })
    validateSoon()
  }
  const move = (i: number, dir: -1 | 1) => update((d) => { const j = i + dir; if (j < 0 || j >= d.participants.length) return; [d.participants[i], d.participants[j]] = [d.participants[j], d.participants[i]] })
  const duplicate = (i: number) => { update((d) => { d.participants.splice(i + 1, 0, { ...JSON.parse(JSON.stringify(d.participants[i])), uid: uid('r') }) }); validateSoon() }
  const removeAt = (i: number) => { update((d) => { d.participants.splice(i, 1) }); validateSoon() }
  const add = () => {
    update((d) => { d.participants.push({ uid: uid('r'), name: '', idNumber: '', extra: {}, certNo: '', overrides: {}, confidence: 1, flags: ['missing_name', 'missing_id'], status: 'error', source: 'manual' }) })
    setPageNo(Math.floor(parts.length / PAGE_SIZE))
  }
  const selected = parts.filter((p) => p.selected)
  const removeSelected = async () => {
    if (!selected.length) return
    if (!(await confirmDialog({ title: 'Remove participants', message: `Remove ${selected.length} selected participant(s)?`, confirmLabel: 'Remove', danger: true }))) return
    update((d) => { d.participants = d.participants.filter((p) => !p.selected) })
    validateSoon()
  }
  const fixZeros = () => {
    update((d) => d.participants.forEach((p) => {
      if (p.flags.includes('possible_lost_leading_zero')) {
        const dgt = ('0' + p.idNumber.replace(/\D/g, ''))
        p.idNumber = opts.idFormat === 'mykad' ? `${dgt.slice(0, 6)}-${dgt.slice(6, 8)}-${dgt.slice(8)}` : dgt
      }
    }))
    validateSoon()
    toast.success('Leading zeros restored for 11-digit IDs.')
  }
  const sortBy = (key: 'name' | 'idNumber' | 'status') => update((d) => {
    const rank: Record<string, number> = { error: 0, warning: 1, ok: 2 }
    d.participants.sort((a, b) => key === 'status' ? (rank[a.status || 'ok'] - rank[b.status || 'ok']) : String(a[key]).localeCompare(String(b[key])))
  })

  useEffect(() => { if (parts.length && parts.some((p) => !p.status)) validate() }, [])

  const filtered = useMemo(() => {
    const qq = q.trim().toLowerCase()
    return parts.map((p, i) => ({ p, i })).filter(({ p }) =>
      (statusFilter === 'all' || (p.status || 'ok') === statusFilter) &&
      (!qq || p.name.toLowerCase().includes(qq) || p.idNumber.toLowerCase().includes(qq) || p.idNumber.replace(/\D/g, '').includes(qq.replace(/\D/g, '') || '\u0000')))
  }, [parts, q, statusFilter])
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const view = filtered.slice(pageNo * PAGE_SIZE, (pageNo + 1) * PAGE_SIZE)
  const counts = { ok: parts.filter((p) => (p.status || 'ok') === 'ok').length, warning: parts.filter((p) => p.status === 'warning').length, error: parts.filter((p) => p.status === 'error').length }
  const lostZeros = parts.filter((p) => p.flags.includes('possible_lost_leading_zero')).length
  const s = sheet?.sheets[sheetIdx]

  return (
    <div>
      <div className="page-wrap">
        <h2>Step 2 · Participant data</h2>
        <p className="muted small">Paste a list, upload a spreadsheet or link a Google Sheet. Data is processed on this computer.</p>

        <div className="card">
          <div className="row wrap" style={{ gap: 16 }}>
            <label className="check"><input type="checkbox" checked={opts.uppercase} onChange={(e) => reformat({ ...opts, uppercase: e.target.checked })} /> Convert names to UPPERCASE</label>
            <label className="row small">ID formatting
              <select className="input sm" value={opts.idFormat} onChange={(e) => reformat({ ...opts, idFormat: e.target.value as any })}>
                <option value="mykad">Malaysian IC (XXXXXX-XX-XXXX)</option>
                <option value="none">No formatting (remove spaces/dashes)</option>
                <option value="custom">Custom pattern</option>
                <option value="preserve">Preserve original input</option>
              </select>
            </label>
            {opts.idFormat === 'custom' && <label className="row small">Pattern <input className="input sm mono" style={{ width: 160 }} value={opts.customPattern} onChange={(e) => update((d) => { d.dataOptions.customPattern = e.target.value }, { key: 'pattern' })} onBlur={() => reformat(opts)} title="# = one letter/digit from the input" /></label>}
            <span className="tiny muted">IDs are always kept as text — leading zeros are preserved. 12-digit numbers are treated as MyKad.</span>
          </div>
        </div>

        {usesCertNo && (
          <div className="card">
            <div className="card-head">
              <Hash size={18} color="var(--primary)" /><h3>Certificate ID</h3>
              <span className="badge ok">Detected on your template</span>
              <span className="small muted">{certLabel ? `“${certLabel}”` : ''}</span>
            </div>
            <p className="small muted" style={{ marginTop: -4 }}>Each participant gets the next number, starting from the first ID below. Numbers follow the order of the participant list.</p>
            <CertNumberSettings />
          </div>
        )}

        <div className="card">
          <div className="tab-row">
            <button className={tab === 'text' ? 'on' : ''} onClick={() => setTab('text')}><ClipboardPaste size={15} /> Paste text</button>
            <button className={tab === 'file' ? 'on' : ''} onClick={() => setTab('file')}><FileSpreadsheet size={15} /> CSV / Excel</button>
            <button className={tab === 'google' ? 'on' : ''} onClick={() => setTab('google')}><Link2 size={15} /> Google Sheets</button>
            <span className="spacer" />
            <div className="seg" title="What to do with participants already in the list">
              <button className={mergeMode === 'replace' ? 'on' : ''} onClick={() => setMergeMode('replace')}>Replace list</button>
              <button className={mergeMode === 'append' ? 'on' : ''} onClick={() => setMergeMode('append')}>Add to list</button>
            </div>
          </div>
          {tab === 'text' && (
            <div className="col">
              <textarea className="input mono" rows={10} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false}
                placeholder={'Paste names and ID numbers in almost any format, e.g.\nJohn Doe (123456789012)\nJane Smith, 987654321098\nAhmad bin Ali\n010203045678\n| Name | ID |  (tables from websites, Excel, WhatsApp…)'} />
              <div className="row">
                <button className="btn primary" onClick={parse}><Wand2 size={16} /> Parse data</button>
                <button className="btn" onClick={aiParse} disabled={!settings || settings.ai?.provider === 'none'} title={settings?.ai?.provider === 'none' ? 'Configure Ollama (local) in Settings to enable' : 'Use your configured AI model'}><Sparkles size={16} /> AI parse</button>
                <button className="btn ghost" onClick={() => { setText(''); setUnparsed([]) }}><X size={16} /> Clear input</button>
                <span className="small muted right">{text ? `${text.split('\n').filter((l) => l.trim()).length} line(s)` : ''}</span>
              </div>
              {unparsed.length > 0 && (
                <div className="callout warn small">
                  <b>{unparsed.length} line(s) were not imported</b> — they did not look like a name or ID. Add them manually if needed:
                  <pre className="mono tiny" style={{ margin: '6px 0 0', whiteSpace: 'pre-wrap' }}>{unparsed.slice(0, 20).join('\n')}</pre>
                </div>
              )}
            </div>
          )}
          {tab === 'file' && !sheet && (
            <div className="col">
              <p className="small muted">Upload a .csv, .xlsx or .xls file. You can choose the worksheet and which columns hold the name and ID.</p>
              <FileButton className="btn primary" accept=".csv,.xlsx,.xls,.xlsm,.tsv,.txt" onFile={uploadFile}><FileSpreadsheet size={16} /> Choose spreadsheet…</FileButton>
            </div>
          )}
          {tab === 'google' && !sheet && (
            <div className="col">
              <p className="small muted">Paste the link of a Google Sheet shared as “Anyone with the link can view” or published to the web. No Google account connection is needed. (Requires internet.)</p>
              <div className="row"><input className="input grow" placeholder="https://docs.google.com/spreadsheets/d/…" value={gurl} onChange={(e) => setGurl(e.target.value)} /><button className="btn primary" onClick={fetchGoogle} disabled={!gurl.trim()}>Import sheet</button></div>
            </div>
          )}
          {sheet && s && (
            <div className="col">
              <div className="row">
                {sheet.sheets.length > 1 && (
                  <label className="row small">Worksheet
                    <select className="input sm" value={sheetIdx} onChange={(e) => { const i = +e.target.value; setSheetIdx(i); setMapping(sheet.sheets[i].mapping) }}>
                      {sheet.sheets.map((x, i) => <option key={i} value={i}>{x.name} ({x.rowCount} rows)</option>)}
                    </select>
                  </label>
                )}
                <span className="small muted">{s.rowCount} data row(s). Check the column mapping, then import.</span>
                <button className="btn sm ghost right" onClick={() => setSheet(null)}><X size={14} /> Cancel</button>
              </div>
              <div className="table-wrap" style={{ maxHeight: 340 }}>
                <table className="tbl">
                  <thead>
                    <tr>{s.header.map((h, i) => (
                      <th key={i}>
                        <div className="col" style={{ gap: 4 }}>
                          <span>{h}</span>
                          <select className="input sm" value={mapping[String(i)] || 'ignore'} onChange={(e) => setMapping({ ...mapping, [String(i)]: e.target.value })}>
                            <option value="ignore">Ignore</option>
                            <option value="name">Participant name</option>
                            <option value="id">ID number</option>
                            <option value="certNo">Certificate number</option>
                            <option value="extra">Custom field {'{'}{h.toUpperCase().replace(/\W+/g, '_')}{'}'}</option>
                          </select>
                        </div>
                      </th>))}</tr>
                  </thead>
                  <tbody>{s.rows.slice(0, 25).map((r, i) => <tr key={i}>{s.header.map((_, j) => <td key={j} className={mapping[String(j)] === 'ignore' ? 'muted' : ''}>{r[j]}</td>)}</tr>)}</tbody>
                </table>
              </div>
              <div className="row"><button className="btn primary" onClick={importMapped}>Import {s.rowCount} row(s)</button></div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <h3>Participants ({parts.length})</h3>
            <span className="badge ok">{counts.ok} OK</span>
            {counts.warning > 0 && <span className="badge warning">{counts.warning} to review</span>}
            {counts.error > 0 && <span className="badge error">{counts.error} to fix</span>}
          </div>
          <div className="row wrap" style={{ marginBottom: 10 }}>
            <div className="row" style={{ position: 'relative' }}>
              <Search size={15} style={{ position: 'absolute', left: 8, color: 'var(--text-3)' }} />
              <input className="input" style={{ paddingLeft: 28, width: 230 }} placeholder="Search name or ID" value={q} onChange={(e) => { setQ(e.target.value); setPageNo(0) }} />
            </div>
            <select className="input" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value as any); setPageNo(0) }}>
              <option value="all">All statuses</option><option value="ok">OK</option><option value="warning">Review</option><option value="error">Needs fix</option>
            </select>
            <button className="btn sm" onClick={add}><Plus size={14} /> Add participant</button>
            <button className="btn sm danger" disabled={!selected.length} onClick={removeSelected}><Trash2 size={14} /> Remove selected ({selected.length})</button>
            <button className="btn sm" onClick={() => validate().then(() => toast.success('Validation complete'))}><ListChecks size={14} /> Validate all</button>
            {lostZeros > 0 && <button className="btn sm" onClick={fixZeros} title="Excel often stores IC numbers as numbers and drops the first 0">Restore leading zero ({lostZeros})</button>}
          </div>
          {parts.length === 0 ? <div className="callout">No participants yet. Paste or import data above.</div> : (
            <>
              <div className="table-wrap" style={{ maxHeight: 520 }}>
                <table className="tbl">
                  <thead>
                    <tr>
                      <th><input type="checkbox" checked={view.length > 0 && view.every(({ p }) => p.selected)} onChange={(e) => update((d) => view.forEach(({ i }) => { d.participants[i].selected = e.target.checked }), { history: false })} /></th>
                      <th>No.</th>
                      <th className="sortable" onClick={() => sortBy('name')} title="Sort list by name">Name ↕</th>
                      <th className="sortable" onClick={() => sortBy('idNumber')} title="Sort list by ID">ID number ↕</th>
                      <th>Certificate ID</th>
                      <th className="sortable" onClick={() => sortBy('status')} title="Sort by status">Status ↕</th>
                      <th>Conf.</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {view.map(({ p, i }) => (
                      <tr key={p.uid} className={p.selected ? 'sel' : ''}>
                        <td><input type="checkbox" checked={!!p.selected} onChange={(e) => update((d) => { d.participants[i].selected = e.target.checked }, { history: false })} /></td>
                        <td className="muted">{i + 1}</td>
                        <td style={{ minWidth: 260 }}><input className="input" value={p.name} onChange={(e) => edit(p.uid, { name: opts.uppercase ? e.target.value.toUpperCase() : e.target.value })} /></td>
                        <td style={{ minWidth: 170 }}><input className="input mono" value={p.idNumber} onChange={(e) => edit(p.uid, { idNumber: e.target.value })} /></td>
                        <td style={{ minWidth: 140 }}><input className="input mono" value={p.certNo} placeholder="—" readOnly={!!project.certNumber.autoAssign && usesCertNo} title={project.certNumber.autoAssign && usesCertNo ? 'Assigned automatically – change the first ID above or turn off automatic numbering to edit' : ''} onChange={(e) => edit(p.uid, { certNo: e.target.value })} /></td>
                        <td title={p.flags.map((f) => FLAG_TEXT[f] || f).join('\n')}>
                          <StatusBadge status={p.status} />
                          {p.flags.filter((f) => f !== 'ic_unusual_date').slice(0, 2).map((f) => <div key={f} className="tiny muted">{FLAG_TEXT[f] || f}</div>)}
                        </td>
                        <td className="tiny muted">{Math.round((p.confidence ?? 1) * 100)}%</td>
                        <td>
                          <div className="row" style={{ gap: 2 }}>
                            <button className="btn xs icon ghost" title="Move up" onClick={() => move(i, -1)}><ArrowUp size={13} /></button>
                            <button className="btn xs icon ghost" title="Move down" onClick={() => move(i, 1)}><ArrowDown size={13} /></button>
                            <button className="btn xs icon ghost" title="Duplicate" onClick={() => duplicate(i)}><Copy size={13} /></button>
                            <button className="btn xs icon ghost danger" title="Delete" onClick={() => removeAt(i)}><Trash2 size={13} /></button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {pages > 1 && (
                <div className="row" style={{ marginTop: 8 }}>
                  <button className="btn sm" disabled={pageNo === 0} onClick={() => setPageNo(pageNo - 1)}><ArrowLeft size={14} /></button>
                  <span className="small">Rows {pageNo * PAGE_SIZE + 1}–{Math.min(filtered.length, (pageNo + 1) * PAGE_SIZE)} of {filtered.length}</span>
                  <button className="btn sm" disabled={pageNo >= pages - 1} onClick={() => setPageNo(pageNo + 1)}><ArrowRight size={14} /></button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
      <div className="footer-nav">
        <button className="btn" onClick={() => update((d) => { d.step = 1 }, { history: false })}><ArrowLeft size={16} /> Template</button>
        <button className="btn primary" disabled={!parts.length} onClick={() => update((d) => { d.step = 3 }, { history: false })}>Continue to review <ArrowRight size={16} /></button>
      </div>
      {busy && <BlockingOverlay message={busy} />}
    </div>
  )
}
