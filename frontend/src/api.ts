export class ApiError extends Error {
  detail: string
  status: number
  constructor(message: string, detail = '', status = 0) {
    super(message)
    this.detail = detail
    this.status = status
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    let detail = ''
    try {
      const j = await res.json()
      msg = j.error || msg
      detail = j.detail || ''
    } catch {
      /* not json */
    }
    throw new ApiError(msg, detail, res.status)
  }
  const ct = res.headers.get('content-type') || ''
  if (ct.includes('application/json')) return res.json()
  return (await res.blob()) as unknown as T
}

function wrap(e: unknown): never {
  if (e instanceof ApiError) throw e
  throw new ApiError('Cannot reach the Certificate Studio server. Is it still running?', String(e), 0)
}

export const api = {
  async get<T = any>(url: string): Promise<T> {
    try { return await handle<T>(await fetch(url)) } catch (e) { wrap(e) }
  },
  async post<T = any>(url: string, body?: unknown): Promise<T> {
    try {
      return await handle<T>(await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) }))
    } catch (e) { wrap(e) }
  },
  async put<T = any>(url: string, body: unknown): Promise<T> {
    try {
      return await handle<T>(await fetch(url, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }))
    } catch (e) { wrap(e) }
  },
  async del<T = any>(url: string): Promise<T> {
    try { return await handle<T>(await fetch(url, { method: 'DELETE' })) } catch (e) { wrap(e) }
  },
  async upload<T = any>(url: string, file: File | Blob, name = 'file'): Promise<T> {
    const fd = new FormData()
    fd.append(name, file)
    try { return await handle<T>(await fetch(url, { method: 'POST', body: fd })) } catch (e) { wrap(e) }
  },
  async postBlob(url: string, body: unknown): Promise<Blob> {
    try {
      return await handle<Blob>(await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }))
    } catch (e) { wrap(e) }
  },
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
