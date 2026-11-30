export type ElementType = 'text' | 'image' | 'rect' | 'ellipse' | 'line' | 'arrow' | 'polygon' | 'vector' | 'qr' | 'barcode'

export interface Origin {
  key: string
  kind: 'text' | 'image' | 'vector' | 'raster'
  method?: string
  bbox: [number, number, number, number]
  confidence?: number
  reason?: string
  pdfFont?: string
  fontMatch?: string
  detachable?: boolean
  cover?: string
  xref?: number
}

export interface Shadow { color: string; dx: number; dy: number; opacity: number }

export interface VPath {
  d: string; fill: string | null; stroke: string | null; strokeWidth: number; evenOdd: boolean
  fillOpacity: number; strokeOpacity: number; lineCap: number; lineJoin: number
}

export interface Element {
  id: string
  type: ElementType
  name: string
  role: string
  x: number; y: number; width: number; height: number
  rotation: number
  opacity: number
  locked: boolean
  visible: boolean
  groupId?: string | null
  detached?: boolean
  origin?: Origin | null
  detection?: { reason: string; confidence: number }
  suggest?: string
  // text
  text?: string
  fontFamily?: string
  bold?: boolean; italic?: boolean; underline?: boolean
  fontSize?: number
  color?: string
  align?: 'left' | 'center' | 'right' | 'justify'
  vAlign?: 'top' | 'middle' | 'bottom'
  lineHeight?: number
  letterSpacing?: number
  wrap?: boolean
  autoFit?: boolean
  minFontSize?: number
  bgColor?: string | null
  strokeColor?: string | null
  strokeWidth?: number
  shadow?: Shadow | null
  // image
  assetId?: string
  keepRatio?: boolean
  flipX?: boolean; flipY?: boolean
  crop?: { x: number; y: number; width: number; height: number } | null
  // shapes
  fill?: string | null
  stroke?: string | null
  cornerRadius?: number
  points?: number[]
  dash?: number[] | null
  headSize?: number
  // vector
  paths?: VPath[]
  natWidth?: number; natHeight?: number
  // codes
  content?: string
  ecc?: 'L' | 'M' | 'Q' | 'H'
  fg?: string; bg?: string | null
  margin?: number
  showText?: boolean
}

export interface Background { type: 'source' | 'none' | 'color'; sourcePage: number; color: string; removed: string[] }

export interface Page {
  id: string
  name: string
  width: number
  height: number
  background: Background
  kind?: string
  pageMode?: 'static' | 'dynamic' | 'blank'
  elements: Element[]
}

export interface Participant {
  uid: string
  name: string
  idNumber: string
  idType?: string
  originalName?: string
  originalId?: string
  extra: Record<string, string>
  certNo: string
  overrides: Record<string, Partial<Element>>
  confidence: number
  flags: string[]
  status?: 'ok' | 'warning' | 'error'
  source?: string
  selected?: boolean
}

export interface GlobalField { key: string; label: string; value: string }

export interface ArrangementItem { source: number; rotation: number; name: string; blank?: boolean; width?: number; height?: number }

export interface SourcePageInfo { index: number; width: number; height: number; rotation: number; kind: string; orientation: string }

export interface ExportSettings {
  mode: 'single' | 'zip'
  filenamePattern: string
  range: 'all' | 'selected' | 'passed' | 'range' | 'individual'
  rangeFrom: number
  rangeTo: number
  individual?: string[]
  quality: 'high' | 'standard' | 'small' | 'custom'
  dpi: number
  embedFonts: boolean
  title: string
  author: string
  subject: string
  outputName: string
  pageSize?: string
  orientation?: string
  outputDir?: string
}

export interface Project {
  version: number
  id: string
  name: string
  createdAt: string
  updatedAt: string
  source: { filename: string; pages: SourcePageInfo[]; size: number } | null
  arrangement: ArrangementItem[]
  template: { pages: Page[] }
  projectFontIds: string[]
  analysisReport: any
  globals: GlobalField[]
  participants: Participant[]
  dataOptions: { uppercase: boolean; idFormat: 'mykad' | 'none' | 'custom' | 'preserve'; customPattern: string }
  certNumber: { enabled: boolean; format: string; start: number; digits: number; year: number; prefix: string; autoAssign?: boolean }
  exportSettings: ExportSettings
  step: number
  participantsNotSaved?: boolean
}

export interface FontFamily { family: string; source: string; variants: Record<string, string> }

export interface QCIssue { severity: 'error' | 'warning' | 'info'; code: string; message: string; page?: number; elementId?: string }
export interface QCResult {
  summary: { total: number; ready: number; review: number; errors: number; duplicateIds: number; overflow: number; missingFields: number; templateErrors: number; templateWarnings: number; pagesPerCertificate: number }
  template: QCIssue[]
  participants: { uid: string; index: number; name: string; idNumber: string; status: string; issues: QCIssue[] }[]
}
