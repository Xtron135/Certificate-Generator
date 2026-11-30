import { useEffect, useMemo, useRef, useState } from 'react'
import { AlignCenterHorizontal, AlignCenterVertical, AlignEndHorizontal, AlignEndVertical, AlignHorizontalJustifyCenter, AlignStartHorizontal, AlignStartVertical, AlignVerticalJustifyCenter, Bold, Eye, EyeOff, FlipHorizontal, FlipVertical, Group, Italic, Lock, RotateCcw, Trash2, Underline, Ungroup, Unlock, Upload, Wand2 } from 'lucide-react'
import { api } from '../api'
import { confirmDialog, effective, patchElement, patchElements, toast, useStore } from '../store'
import { ColorInput, FileButton, NumInput } from '../components/ui'
import type { Element, Page } from '../types'
import { availableFields } from '../lib/fields'
import { getFamilies, loadFamilies, resolveFont } from '../lib/fonts'
import { align, deleteSelected, detach, distribute, groupSelected, reorder, ungroupSelected } from './actions'

const PAGE_SIZES: Record<string, [number, number]> = { A4: [595.28, 841.89], A5: [419.53, 595.28], A3: [841.89, 1190.55], Letter: [612, 792], Legal: [612, 1008] }

export function Properties() {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const page = project.template.pages[ui.pageIndex]
  const sel = page.elements.filter((e) => ui.selectedIds.includes(e.id))
  if (!sel.length) return <PageProps page={page} />
  if (sel.length > 1) return <MultiProps sel={sel} />
  return <SingleProps el={effective(sel[0], project, ui.participantIndex)} base={sel[0]} />
}

function Section({ title, children, right }: { title: string; children: React.ReactNode; right?: React.ReactNode }) {
  return <div className="side-section"><div className="row" style={{ marginBottom: 8 }}><h4 style={{ margin: 0 }}>{title}</h4><span className="spacer" />{right}</div>{children}</div>
}

function AlignBar({ toPage }: { toPage: boolean }) {
  return (
    <div className="row" style={{ gap: 2, flexWrap: 'wrap' }}>
      <button className="btn xs icon" title="Align left" onClick={() => align('left', toPage)}><AlignStartVertical size={14} /></button>
      <button className="btn xs icon" title="Align centre" onClick={() => align('hcenter', toPage)}><AlignCenterVertical size={14} /></button>
      <button className="btn xs icon" title="Align right" onClick={() => align('right', toPage)}><AlignEndVertical size={14} /></button>
      <button className="btn xs icon" title="Align top" onClick={() => align('top', toPage)}><AlignStartHorizontal size={14} /></button>
      <button className="btn xs icon" title="Align middle" onClick={() => align('vcenter', toPage)}><AlignCenterHorizontal size={14} /></button>
      <button className="btn xs icon" title="Align bottom" onClick={() => align('bottom', toPage)}><AlignEndHorizontal size={14} /></button>
    </div>
  )
}

function PageProps({ page }: { page: Page }) {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const update = useStore((s) => s.update)
  const setPage = (fn: (p: Page) => void) => update((d) => fn(d.template.pages[ui.pageIndex] as Page))
  const preset = Object.entries(PAGE_SIZES).find(([, [w, h]]) => (Math.abs(w - page.width) < 1 && Math.abs(h - page.height) < 1) || (Math.abs(h - page.width) < 1 && Math.abs(w - page.height) < 1))?.[0] || 'custom'
  return (
    <>
      <Section title="Page">
        <div className="col">
          <label className="field">Name<input className="input sm" value={page.name} onChange={(e) => setPage((p) => { p.name = e.target.value })} /></label>
          <label className="field">Size
            <select className="input sm" value={preset} onChange={(e) => { const s = PAGE_SIZES[e.target.value]; if (s) setPage((p) => { const land = p.width > p.height; p.width = land ? s[1] : s[0]; p.height = land ? s[0] : s[1] }) }}>
              {Object.keys(PAGE_SIZES).map((k) => <option key={k}>{k}</option>)}<option value="custom">Custom / original</option>
            </select>
          </label>
          <div className="prop-grid">
            <label className="field">Width (pt)<NumInput value={page.width} min={50} max={5000} onChange={(v) => setPage((p) => { p.width = v })} /></label>
            <label className="field">Height (pt)<NumInput value={page.height} min={50} max={5000} onChange={(v) => setPage((p) => { p.height = v })} /></label>
          </div>
          <button className="btn sm" onClick={() => setPage((p) => { const w = p.width; p.width = p.height; p.height = w })}>Swap portrait / landscape</button>
          <span className="tiny muted">{(page.width / 72 * 25.4).toFixed(0)} × {(page.height / 72 * 25.4).toFixed(0)} mm. The original PDF background stretches to the page size.</span>
        </div>
      </Section>
      <Section title="Background">
        <div className="col">
          <select className="input sm" value={page.background.type} onChange={(e) => setPage((p) => { p.background.type = e.target.value as any })}>
            <option value="source">Original PDF page</option><option value="color">Solid colour</option><option value="none">None (white)</option>
          </select>
          {page.background.type === 'source' && project.source && (
            <label className="field">Template page
              <select className="input sm" value={page.background.sourcePage} onChange={(e) => setPage((p) => { p.background.sourcePage = +e.target.value })}>
                {project.arrangement.map((a, i) => <option key={i} value={i}>{i + 1}. {a.name}</option>)}
              </select>
            </label>
          )}
          {page.background.type === 'color' && <ColorInput value={page.background.color} onChange={(v) => setPage((p) => { p.background.color = v || '#ffffff' })} />}
          {page.background.removed.length > 0 && page.background.type === 'source' && <span className="tiny muted">{page.background.removed.length} original element(s) removed from the background (converted or deleted).</span>}
        </div>
      </Section>
      <Section title="Page content">
        <select className="input sm" value={page.pageMode || 'static'} onChange={(e) => setPage((p) => { p.pageMode = e.target.value as any })}>
          <option value="dynamic">Contains participant information</option>
          <option value="static">Static (same for everyone)</option>
          <option value="blank">Blank (printed empty)</option>
        </select>
      </Section>
      <div className="side-section"><p className="small muted">Select an element on the canvas to edit it. Hold <span className="kbd">Shift</span> to select several, or drag a box around them.</p></div>
    </>
  )
}

function MultiProps({ sel }: { sel: Element[] }) {
  const texts = sel.filter((e) => e.type === 'text')
  const allLocked = sel.every((e) => e.locked)
  return (
    <>
      <Section title={`${sel.length} elements selected`}>
        <div className="col">
          <span className="small muted">Align to selection</span>
          <AlignBar toPage={false} />
          <span className="small muted">Align to page</span>
          <AlignBar toPage />
          <div className="row wrap">
            <button className="btn xs" onClick={() => distribute('h')}><AlignHorizontalJustifyCenter size={13} /> Distribute ↔</button>
            <button className="btn xs" onClick={() => distribute('v')}><AlignVerticalJustifyCenter size={13} /> Distribute ↕</button>
          </div>
          <div className="row wrap">
            <button className="btn xs" onClick={groupSelected}><Group size={13} /> Group</button>
            <button className="btn xs" onClick={ungroupSelected}><Ungroup size={13} /> Ungroup</button>
            <button className="btn xs" onClick={() => patchElements(sel.map((e) => ({ id: e.id, patch: { locked: !allLocked } })))}>{allLocked ? <Unlock size={13} /> : <Lock size={13} />} {allLocked ? 'Unlock' : 'Lock'}</button>
            <button className="btn xs danger" onClick={deleteSelected}><Trash2 size={13} /> Delete</button>
          </div>
        </div>
      </Section>
      {texts.length > 1 && (
        <Section title={`Format ${texts.length} text elements`}>
          <div className="col">
            <FontPicker value={texts[0].fontFamily} onChange={(f) => patchElements(texts.map((e) => ({ id: e.id, patch: { fontFamily: f } })))} />
            <div className="row">
              <NumInput value={texts[0].fontSize} min={2} max={400} onChange={(v) => patchElements(texts.map((e) => ({ id: e.id, patch: { fontSize: v } })))} title="Font size" className="num" />
              <ColorInput value={texts[0].color} onChange={(v) => patchElements(texts.map((e) => ({ id: e.id, patch: { color: v || '#000000' } })))} />
              <button className="btn xs icon" onClick={() => patchElements(texts.map((e) => ({ id: e.id, patch: { bold: !texts[0].bold } })))}><Bold size={13} /></button>
              <button className="btn xs icon" onClick={() => patchElements(texts.map((e) => ({ id: e.id, patch: { italic: !texts[0].italic } })))}><Italic size={13} /></button>
            </div>
          </div>
        </Section>
      )}
    </>
  )
}

export function FontPicker({ value, onChange, bold, italic }: { value?: string; onChange: (f: string) => void; bold?: boolean; italic?: boolean }) {
  const [fams, setFams] = useState(getFamilies())
  const [q, setQ] = useState(value || '')
  const [gf, setGf] = useState('')
  useEffect(() => setQ(value || ''), [value])
  useEffect(() => { if (!fams.length) loadFamilies(useStore.getState().project?.id).then(setFams) }, [])
  const res = resolveFont(value, bold, italic)
  const addGoogle = async () => {
    if (!gf.trim()) return
    try {
      const r = await api.post('/api/fonts/google', { family: gf.trim() })
      setFams(await loadFamilies(useStore.getState().project?.id))
      toast.success(`Added ${r.added.length} style(s) of ${gf}`)
      onChange(r.added[0]?.family || gf.trim())
      setGf('')
    } catch (e) { toast.error(e) }
  }
  const upload = async (f: File) => {
    try {
      await api.upload('/api/fonts/upload', f)
      setFams(await loadFamilies(useStore.getState().project?.id))
      toast.success('Font added')
    } catch (e) { toast.error(e) }
  }
  const groups: Record<string, string> = { project: 'From this PDF', bundled: 'Included with Certificate Studio', user: 'Added by you', system: 'Installed on this computer' }
  return (
    <div className="col" style={{ gap: 4 }}>
      <select className="input sm" value={fams.some((f) => f.family === value) ? value : ''} onChange={(e) => onChange(e.target.value)} style={{ fontFamily: 'inherit' }}>
        {!fams.some((f) => f.family === value) && <option value="">{value || 'Choose font'} (not installed)</option>}
        {Object.entries(groups).map(([src, label]) => {
          const list = fams.filter((f) => f.source === src)
          return list.length ? <optgroup key={src} label={label}>{list.map((f) => <option key={f.family} value={f.family}>{f.family}</option>)}</optgroup> : null
        })}
      </select>
      {res.warning && <span className="tiny" style={{ color: 'var(--warn)' }}>{res.warning}</span>}
      <details className="tiny">
        <summary className="muted" style={{ cursor: 'pointer' }}>More fonts…</summary>
        <div className="col" style={{ marginTop: 6 }}>
          <div className="row"><input className="input sm grow" placeholder="Google Fonts name, e.g. Lobster" value={gf} onChange={(e) => setGf(e.target.value)} /><button className="btn xs" onClick={addGoogle}>Add</button></div>
          <span className="muted">Downloading Google Fonts needs internet. Downloaded fonts then work offline.</span>
          <FileButton className="btn xs" accept=".ttf,.otf" onFile={upload}><Upload size={12} /> Upload .ttf / .otf</FileButton>
          <input className="input sm" list="font-list" value={q} placeholder="Type a font name" onChange={(e) => setQ(e.target.value)} onBlur={() => q && q !== value && onChange(q)} />
          <datalist id="font-list">{fams.map((f) => <option key={f.family} value={f.family} />)}</datalist>
        </div>
      </details>
    </div>
  )
}

function SingleProps({ el, base }: { el: Element; base: Element }) {
  const project = useStore((s) => s.project)!
  const ui = useStore((s) => s.ui)
  const update = useStore((s) => s.update)
  const set = (patch: Partial<Element>, key?: string) => patchElement(el.id, patch, key)
  const participant = project.participants[ui.participantIndex]
  const hasOverride = !!participant?.overrides?.[el.id]
  const textRef = useRef<HTMLTextAreaElement>(null)
  const fields = useMemo(() => availableFields(project), [project.globals, project.participants.length])

  if (el.origin && !el.detached) {
    return (
      <Section title={el.name || 'Detected element'}>
        <div className="col">
          <div className="callout small">This {el.type === 'vector' ? 'shape' : el.type} is part of the <b>original PDF background</b>. It is reproduced exactly as in your template.</div>
          {el.type === 'text' && <div className="small">“{el.text}”</div>}
          <button className="btn primary" disabled={el.origin.detachable === false} onClick={() => detach([el.id], true)}><Wand2 size={15} /> Make editable</button>
          {el.origin.detachable === false && <span className="tiny muted">This element is too complex to convert into an editable object.</span>}
          <button className="btn danger" onClick={deleteSelected}><Trash2 size={15} /> Remove from certificate</button>
          <span className="tiny muted">Detected as {el.role} · {Math.round((el.origin.confidence || 0) * 100)}% confidence · method: {el.origin.method}</span>
        </div>
      </Section>
    )
  }

  // A sentence/paragraph should keep its font size and wrap onto new lines instead of shrinking.
  const setText = (text: string, key?: string) => {
    const words = text.replace(/\{[^}]*\}/g, ' ').split(/\s+/).filter(Boolean).length
    if (words >= 4 && el.autoFit && el.wrap === false) {
      set({ text, autoFit: false, wrap: true, vAlign: 'top' }, key)
      toast.info('This text is a sentence, so it now keeps its font size and wraps onto new lines. (Change it under “Shrink text to fit”.)')
    } else set({ text }, key)
  }
  const insertField = (key: string) => {
    const ta = textRef.current
    const t = el.text || ''
    const pos = ta ? ta.selectionStart : t.length
    const end = ta ? ta.selectionEnd : t.length
    setText(t.slice(0, pos) + `{${key}}` + t.slice(end))
  }

  return (
    <>
      {ui.overrideMode && participant && (
        <div className="callout warn small" style={{ borderRadius: 0 }}>Editing <b>only for {participant.name || `participant ${ui.participantIndex + 1}`}</b>. Turn off “This participant only” to change the template for everyone.</div>
      )}
      {hasOverride && (
        <div className="callout small" style={{ borderRadius: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <span className="grow">This participant has custom changes for this element.</span>
          <button className="btn xs" onClick={() => update((d) => { delete d.participants[ui.participantIndex].overrides[el.id] })}><RotateCcw size={12} /> Reset</button>
        </div>
      )}
      <Section title={el.type === 'vector' ? 'Shape (from PDF)' : el.type === 'qr' ? 'QR code' : el.type[0].toUpperCase() + el.type.slice(1)}
        right={<div className="row" style={{ gap: 2 }}>
          <button className="btn xs icon" title={el.visible ? 'Hide' : 'Show'} onClick={() => set({ visible: !el.visible })}>{el.visible ? <Eye size={13} /> : <EyeOff size={13} />}</button>
          <button className="btn xs icon" title={el.locked ? 'Unlock' : 'Lock'} onClick={() => set({ locked: !el.locked })}>{el.locked ? <Lock size={13} /> : <Unlock size={13} />}</button>
          <button className="btn xs icon danger" title="Delete" onClick={deleteSelected}><Trash2 size={13} /></button>
        </div>}>
        <div className="col">
          <input className="input sm" value={base.name} placeholder="Element name" onChange={(e) => update((d) => { for (const p of d.template.pages) { const x = p.elements.find((y) => y.id === el.id); if (x) x.name = e.target.value } }, { key: `name:${el.id}` })} />
          <div className="prop-grid">
            <label className="field">X<NumInput value={el.x} onChange={(v) => set({ x: v })} /></label>
            <label className="field">Y<NumInput value={el.y} onChange={(v) => set({ y: v })} /></label>
            <label className="field">Width<NumInput value={el.width} min={1} onChange={(v) => set(el.keepRatio ? { width: v, height: el.height * v / el.width } : { width: v })} /></label>
            <label className="field">Height<NumInput value={el.height} min={1} onChange={(v) => set(el.keepRatio ? { height: v, width: el.width * v / el.height } : { height: v })} /></label>
            <label className="field">Rotation°<NumInput value={el.rotation} min={-360} max={360} onChange={(v) => set({ rotation: v })} /></label>
            <label className="field">Opacity %<NumInput value={Math.round((el.opacity ?? 1) * 100)} min={0} max={100} onChange={(v) => set({ opacity: v / 100 })} /></label>
          </div>
          {(el.type === 'image' || el.type === 'vector' || el.type === 'qr') && <label className="check small"><input type="checkbox" checked={!!el.keepRatio} onChange={(e) => set({ keepRatio: e.target.checked })} /> Keep aspect ratio when resizing</label>}
          <div className="row"><span className="small muted">Align to page</span><AlignBar toPage /></div>
          <div className="row wrap" style={{ gap: 4 }}>
            <button className="btn xs" onClick={() => reorder('top')}>Bring to front</button>
            <button className="btn xs" onClick={() => reorder('up')}>Forward</button>
            <button className="btn xs" onClick={() => reorder('down')}>Backward</button>
            <button className="btn xs" onClick={() => reorder('bottom')}>Send to back</button>
          </div>
          {el.origin && <button className="btn xs" onClick={async () => { if (await confirmDialog({ title: 'Restore original', message: 'Put the original element back into the PDF background and discard your edits to it?', confirmLabel: 'Restore' })) detach([el.id], false) }}><RotateCcw size={12} /> Restore original from PDF</button>}
        </div>
      </Section>

      {el.type === 'text' && (
        <>
          <Section title="Text">
            <div className="col">
              <textarea id="prop-text" ref={textRef} className="input" rows={3} value={el.text || ''} onChange={(e) => setText(e.target.value, `text:${el.id}`)} />
              <select className="input sm" value="" onChange={(e) => { if (e.target.value) insertField(e.target.value) }}>
                <option value="">+ Insert dynamic field…</option>
                {fields.map((f) => <option key={f.key} value={f.key}>{`{${f.key}}`} – {f.label}</option>)}
              </select>
              <FontPicker value={el.fontFamily} bold={el.bold} italic={el.italic} onChange={(f) => set({ fontFamily: f })} />
              <div className="row">
                <label className="field" style={{ width: 70 }}>Size<NumInput value={el.fontSize} min={2} max={500} step={0.5} onChange={(v) => set({ fontSize: v })} /></label>
                <label className="field">Colour<ColorInput value={el.color} onChange={(v) => set({ color: v || '#000000' })} /></label>
                <div className="col" style={{ gap: 2 }}><span className="small muted">Style</span>
                  <div className="row" style={{ gap: 2 }}>
                    <button className={`btn xs icon ${el.bold ? 'active' : ''}`} title="Bold" onClick={() => set({ bold: !el.bold })}><Bold size={13} /></button>
                    <button className={`btn xs icon ${el.italic ? 'active' : ''}`} title="Italic" onClick={() => set({ italic: !el.italic })}><Italic size={13} /></button>
                    <button className={`btn xs icon ${el.underline ? 'active' : ''}`} title="Underline" onClick={() => set({ underline: !el.underline })}><Underline size={13} /></button>
                  </div>
                </div>
              </div>
              <div className="row">
                <div className="seg">
                  {(['left', 'center', 'right', 'justify'] as const).map((a) => <button key={a} className={el.align === a ? 'on' : ''} onClick={() => set({ align: a })} title={`Align ${a}`}>{a === 'left' ? '⇤' : a === 'center' ? '↔' : a === 'right' ? '⇥' : '☰'}</button>)}
                </div>
                <div className="seg">
                  {(['top', 'middle', 'bottom'] as const).map((a) => <button key={a} className={el.vAlign === a ? 'on' : ''} onClick={() => set({ vAlign: a })} title={`Vertical ${a}`}>{a === 'top' ? '⤒' : a === 'middle' ? '↕' : '⤓'}</button>)}
                </div>
              </div>
              <div className="prop-grid">
                <label className="field">Line spacing<NumInput value={el.lineHeight} min={0.5} max={4} step={0.05} onChange={(v) => set({ lineHeight: v })} /></label>
                <label className="field">Letter spacing<NumInput value={el.letterSpacing} min={-5} max={50} step={0.1} onChange={(v) => set({ letterSpacing: v })} /></label>
              </div>
              <label className="check small"><input type="checkbox" checked={el.wrap !== false} onChange={(e) => set({ wrap: e.target.checked })} /> Wrap long lines</label>
              <label className="check small"><input type="checkbox" checked={!!el.autoFit} onChange={(e) => set({ autoFit: e.target.checked })} /> Shrink text to fit the box</label>
              {el.autoFit && <label className="row small">Smallest size <NumInput value={el.minFontSize} min={2} max={200} className="num" onChange={(v) => set({ minFontSize: v })} /> pt</label>}
            </div>
          </Section>
          <Section title="Effects">
            <div className="col">
              <div className="row"><span className="small grow">Box background</span><ColorInput allowNone value={el.bgColor} onChange={(v) => set({ bgColor: v })} /></div>
              <div className="row"><span className="small grow">Outline</span><ColorInput allowNone value={el.strokeColor} onChange={(v) => set({ strokeColor: v, strokeWidth: v ? el.strokeWidth || 0.5 : 0 })} />{el.strokeColor && <NumInput value={el.strokeWidth} min={0} max={10} step={0.1} className="num" onChange={(v) => set({ strokeWidth: v })} />}</div>
              <div className="row"><span className="small grow">Shadow</span><ColorInput allowNone value={el.shadow?.color} onChange={(v) => set({ shadow: v ? { color: v, dx: el.shadow?.dx ?? 1.5, dy: el.shadow?.dy ?? 1.5, opacity: el.shadow?.opacity ?? 0.4 } : null })} /></div>
              {el.shadow && <div className="row small">dx <NumInput className="num" value={el.shadow.dx} onChange={(v) => set({ shadow: { ...el.shadow!, dx: v } })} /> dy <NumInput className="num" value={el.shadow.dy} onChange={(v) => set({ shadow: { ...el.shadow!, dy: v } })} /></div>}
            </div>
          </Section>
        </>
      )}

      {el.type === 'image' && (
        <Section title="Image">
          <div className="col">
            <div className="row wrap">
              <FileButton className="btn xs" accept="image/*" onFile={async (f) => { try { const r = await api.upload(`/api/projects/${project.id}/assets`, f); set({ assetId: r.assetId, crop: null, height: el.width * r.height / r.width }) } catch (e) { toast.error(e) } }}><Upload size={12} /> Replace image</FileButton>
              <button className={`btn xs ${el.flipX ? 'active' : ''}`} onClick={() => set({ flipX: !el.flipX })}><FlipHorizontal size={12} /> Flip H</button>
              <button className={`btn xs ${el.flipY ? 'active' : ''}`} onClick={() => set({ flipY: !el.flipY })}><FlipVertical size={12} /> Flip V</button>
            </div>
            <span className="small muted">Crop (% of original image)</span>
            {(['x', 'y', 'width', 'height'] as const).map((k) => {
              const c = el.crop || { x: 0, y: 0, width: 1, height: 1 }
              return (
                <label key={k} className="row small"><span style={{ width: 50 }}>{k === 'x' ? 'Left' : k === 'y' ? 'Top' : k === 'width' ? 'Width' : 'Height'}</span>
                  <input type="range" className="grow" min={k === 'width' || k === 'height' ? 5 : 0} max={100} value={Math.round(c[k] * 100)}
                    onChange={(e) => { const v = +e.target.value / 100; const n = { ...c, [k]: v }; n.width = Math.min(n.width, 1 - n.x); n.height = Math.min(n.height, 1 - n.y); set({ crop: n }, `crop:${el.id}`) }} />
                  <span className="tiny" style={{ width: 30 }}>{Math.round(c[k] * 100)}%</span>
                </label>
              )
            })}
            {el.crop && <button className="btn xs" onClick={() => set({ crop: null })}>Reset crop</button>}
          </div>
        </Section>
      )}

      {['rect', 'ellipse', 'polygon', 'line', 'arrow'].includes(el.type) && (
        <Section title="Fill & stroke">
          <div className="col">
            {el.type !== 'line' && el.type !== 'arrow' && <div className="row"><span className="small grow">Fill</span><ColorInput allowNone value={el.fill} onChange={(v) => set({ fill: v })} /></div>}
            <div className="row"><span className="small grow">Stroke</span><ColorInput allowNone={el.type !== 'line' && el.type !== 'arrow'} value={el.stroke} onChange={(v) => set({ stroke: v, strokeWidth: v ? el.strokeWidth || 1 : 0 })} /></div>
            <div className="prop-grid">
              <label className="field">Stroke width<NumInput value={el.strokeWidth} min={0} max={100} step={0.5} onChange={(v) => set({ strokeWidth: v })} /></label>
              {el.type === 'rect' && <label className="field">Corner radius<NumInput value={el.cornerRadius} min={0} max={500} onChange={(v) => set({ cornerRadius: v })} /></label>}
              {el.type === 'arrow' && <label className="field">Arrow head<NumInput value={el.headSize} min={2} max={100} onChange={(v) => set({ headSize: v })} /></label>}
            </div>
            <label className="check small"><input type="checkbox" checked={!!el.dash} onChange={(e) => set({ dash: e.target.checked ? [6, 4] : null })} /> Dashed line</label>
          </div>
        </Section>
      )}

      {el.type === 'vector' && (
        <Section title="Colours">
          <div className="col">
            <span className="small muted">{el.paths?.length || 0} path(s) reconstructed from the PDF.</span>
            <div className="row"><span className="small grow">Recolour fill</span><ColorInput value={el.paths?.find((p) => p.fill)?.fill} onChange={(v) => set({ paths: (el.paths || []).map((p) => (p.fill ? { ...p, fill: v } : p)) })} /></div>
            <div className="row"><span className="small grow">Recolour stroke</span><ColorInput value={el.paths?.find((p) => p.stroke)?.stroke} onChange={(v) => set({ paths: (el.paths || []).map((p) => (p.stroke ? { ...p, stroke: v } : p)) })} /></div>
            <div className="row wrap">
              <button className={`btn xs ${el.flipX ? 'active' : ''}`} onClick={() => set({ flipX: !el.flipX })}><FlipHorizontal size={12} /> Flip H</button>
              <button className={`btn xs ${el.flipY ? 'active' : ''}`} onClick={() => set({ flipY: !el.flipY })}><FlipVertical size={12} /> Flip V</button>
            </div>
          </div>
        </Section>
      )}

      {(el.type === 'qr' || el.type === 'barcode') && (
        <Section title={el.type === 'qr' ? 'QR content' : 'Barcode content'}>
          <div className="col">
            <textarea className="input" rows={2} value={el.content || ''} onChange={(e) => set({ content: e.target.value }, `content:${el.id}`)} />
            <select className="input sm" value="" onChange={(e) => e.target.value && set({ content: (el.content || '') + `{${e.target.value}}` })}>
              <option value="">+ Insert dynamic field…</option>
              {fields.map((f) => <option key={f.key} value={f.key}>{`{${f.key}}`} – {f.label}</option>)}
            </select>
            <span className="tiny muted">Tip: use a verification link such as https://example.com/verify/{'{CERTIFICATE_NUMBER}'}</span>
            <div className="row"><span className="small grow">Colour</span><ColorInput value={el.fg} onChange={(v) => set({ fg: v || '#000000' })} /><span className="small">Background</span><ColorInput allowNone value={el.bg} onChange={(v) => set({ bg: v })} /></div>
            {el.type === 'qr' && <label className="row small">Error correction
              <select className="input sm" value={el.ecc || 'M'} onChange={(e) => set({ ecc: e.target.value as any })}><option value="L">Low</option><option value="M">Medium</option><option value="Q">Quartile</option><option value="H">High</option></select>
            </label>}
            {el.type === 'barcode' && <label className="check small"><input type="checkbox" checked={el.showText !== false} onChange={(e) => set({ showText: e.target.checked })} /> Show text below bars</label>}
          </div>
        </Section>
      )}
    </>
  )
}
