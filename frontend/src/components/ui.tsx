import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, CheckCircle2, Info, Loader2, X, XCircle } from 'lucide-react'
import { useConfirm, useToasts } from '../store'

export function Modal(props: { title: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; size?: 'wide' | 'full' }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && props.onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [props.onClose])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && props.onClose()}>
      <div className={`modal ${props.size || ''}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          <h3>{props.title}</h3>
          <button className="btn ghost icon sm right" onClick={props.onClose} title="Close (Esc)"><X size={16} /></button>
        </div>
        <div className="modal-body">{props.children}</div>
        {props.footer && <div className="modal-foot">{props.footer}</div>}
      </div>
    </div>
  )
}

export function Toasts() {
  const { toasts, remove } = useToasts()
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`}>
          {t.kind === 'success' ? <CheckCircle2 size={18} color="var(--ok)" /> : t.kind === 'error' ? <XCircle size={18} color="var(--err)" /> : t.kind === 'warning' ? <AlertTriangle size={18} color="var(--accent)" /> : <Info size={18} color="var(--primary)" />}
          <div className="grow">
            <div style={{ whiteSpace: 'pre-line' }}>{t.message}</div>
            {t.detail && (
              <details>
                <summary>Technical details</summary>
                <div className="mono" style={{ whiteSpace: 'pre-wrap' }}>{t.detail}</div>
              </details>
            )}
          </div>
          <button className="btn ghost xs icon" onClick={() => remove(t.id)} aria-label="Dismiss"><X size={14} /></button>
        </div>
      ))}
    </div>
  )
}

export function ConfirmHost() {
  const c = useConfirm()
  if (!c.open) return null
  return (
    <Modal title={c.title} onClose={() => c.close(false)}
      footer={<>
        <button className="btn" onClick={() => c.close(false)}>Cancel</button>
        <button className={`btn ${c.danger ? 'danger solid' : 'primary'}`} autoFocus onClick={() => c.close(true)}>{c.confirmLabel}</button>
      </>}>
      <p style={{ whiteSpace: 'pre-line' }}>{c.message}</p>
    </Modal>
  )
}

export function Spinner({ size = 16 }: { size?: number }) {
  return <Loader2 size={size} className="spin" />
}

export function Menu(props: { trigger: (open: () => void) => ReactNode; children: (close: () => void) => ReactNode; left?: boolean }) {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    window.addEventListener('mousedown', h)
    return () => window.removeEventListener('mousedown', h)
  }, [open])
  return (
    <div className="menu-wrap" ref={ref}>
      {props.trigger(() => setOpen((o) => !o))}
      {open && <div className={`menu ${props.left ? 'left' : ''}`}>{props.children(() => setOpen(false))}</div>}
    </div>
  )
}

/** Number input that commits on blur / Enter, so typing doesn't spam history. */
export function NumInput(props: { value: number | undefined; onChange: (v: number) => void; step?: number; min?: number; max?: number; className?: string; title?: string; disabled?: boolean }) {
  const [txt, setTxt] = useState(fmt(props.value))
  useEffect(() => setTxt(fmt(props.value)), [props.value])
  const commit = () => {
    const v = parseFloat(txt)
    if (!isNaN(v)) {
      let c = v
      if (props.min !== undefined) c = Math.max(props.min, c)
      if (props.max !== undefined) c = Math.min(props.max, c)
      if (c !== props.value) props.onChange(c)
      setTxt(fmt(c))
    } else setTxt(fmt(props.value))
  }
  return (
    <input className={`input sm ${props.className || ''}`} value={txt} title={props.title} disabled={props.disabled}
      onChange={(e) => setTxt(e.target.value)} onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === 'Enter') { commit(); (e.target as HTMLInputElement).blur() }
        if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
          e.preventDefault()
          const st = (props.step || 1) * (e.shiftKey ? 10 : 1)
          const v = (parseFloat(txt) || 0) + (e.key === 'ArrowUp' ? st : -st)
          props.onChange(Math.round(v * 100) / 100)
        }
      }} />
  )
}
const fmt = (v: number | undefined) => (v === undefined || v === null || isNaN(v as number) ? '' : String(Math.round((v as number) * 100) / 100))

export function ColorInput(props: { value: string | null | undefined; onChange: (v: string | null) => void; allowNone?: boolean; title?: string }) {
  const v = props.value
  return (
    <span className="row" style={{ gap: 4 }}>
      <input type="color" className="color-input" title={props.title} value={v && /^#[0-9a-f]{6}$/i.test(v) ? v : '#000000'} onChange={(e) => props.onChange(e.target.value)} style={{ opacity: v ? 1 : 0.4 }} />
      {props.allowNone && (
        <button className={`btn xs ${!v ? 'active' : ''}`} title="No colour" onClick={() => props.onChange(null)}>None</button>
      )}
    </span>
  )
}

export function StatusBadge({ status }: { status?: string }) {
  if (status === 'error') return <span className="badge error">Needs fix</span>
  if (status === 'warning') return <span className="badge warning">Review</span>
  return <span className="badge ok">OK</span>
}

export function BlockingOverlay({ message }: { message: string }) {
  return (
    <div className="overlay-block">
      <div className="box"><Spinner size={28} /><div>{message}</div></div>
    </div>
  )
}

export function FileButton(props: { accept: string; onFile: (f: File) => void; children: ReactNode; className?: string; title?: string }) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <>
      <button className={props.className || 'btn'} title={props.title} onClick={() => ref.current?.click()}>{props.children}</button>
      <input ref={ref} type="file" accept={props.accept} hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) props.onFile(f); e.target.value = '' }} />
    </>
  )
}
