// All calls go through the FastAPI backend; the browser never sees database credentials.
// The login token (Viewer / Editor / Administrator) is kept in localStorage and sent as a Bearer header.
const TOKEN_KEY = 'msedcl.token'
const USER_KEY = 'msedcl.user'
const store = {
  get: (k) => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v) } catch { /* private mode */ } },
}
export const session = {
  token: () => store.get(TOKEN_KEY),
  user: () => { try { return JSON.parse(store.get(USER_KEY) || 'null') } catch { return null } },
  save: (token, user) => { store.set(TOKEN_KEY, token); store.set(USER_KEY, JSON.stringify(user)); window.dispatchEvent(new Event('msedcl:auth')) },
  clear: () => { store.set(TOKEN_KEY, null); store.set(USER_KEY, null); window.dispatchEvent(new Event('msedcl:auth')) },
}
// tell every view that network data changed (after a confirmed edit, undo or redo)
export const dataChanged = (detail) => window.dispatchEvent(new CustomEvent('msedcl:data-changed', { detail }))

export class ApiError extends Error {
  constructor(message, status, detail) { super(message); this.status = status; this.detail = detail }
}

async function req(path, opts = {}) {
  const t = session.token()
  const headers = { ...(opts.headers || {}), ...(t ? { Authorization: `Bearer ${t}` } : {}) }
  const r = await fetch(path, { ...opts, headers })
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    const d = body.detail
    const msg = typeof d === 'string' ? d : d?.message || `HTTP ${r.status}`
    if (r.status === 401 && t) session.clear()
    throw new ApiError(msg, r.status, d)
  }
  return r.json()
}
const post = (path, body) => req(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

// Same answer as /api/chat, with a progress event for each agent step. Never re-sent on failure: it may have saved a change.
async function chatStream(message, session_id, onEvent) {
  const t = session.token()
  const r = await fetch('/api/agents/chat', { method: 'POST', body: JSON.stringify({ message, session_id }),
    headers: { 'Content-Type': 'application/json', ...(t ? { Authorization: `Bearer ${t}` } : {}) } })
  if (!r.ok) throw new ApiError(`HTTP ${r.status}`, r.status)
  const reader = r.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value, { stream: !done })
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop()
    for (const block of blocks) {
      const event = JSON.parse(block.replace(/^data: /, ''))
      if (event.type === 'answer') return event.data
      if (event.type === 'error') throw new ApiError(event.detail, 500)
      onEvent(event)
    }
    if (done) throw new ApiError('The connection closed before an answer arrived. Check history before repeating a change.', 0)
  }
}

export const qstr = (f) => {
  const p = Object.entries(f).filter(([, v]) => v !== null && v !== undefined && v !== '')
  return p.length ? '?' + p.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&') : ''
}
export const api = {
  dqSummary: (f = {}) => req(`/api/dq/summary${qstr(f)}`),
  dqOptions: () => req('/api/dq/options'),
  dqRecords: (f) => req(`/api/dq/records${qstr(f)}`),
  dqRecord: (table, id) => req(`/api/dq/record${qstr({ table, id })}`),
  dqAttributes: (f) => req(`/api/dq/attributes${qstr(f)}`),
  dqGap: () => req('/api/dq/gap'),
  dqUpload: (file) => req('/api/dq/model', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file }),
  topology: (source, target, relation) => req(`/api/analysis/topology${qstr({ source, target, relation })}`),
  health: () => req('/api/health'),
  dashboard: (f = {}) => req(`/api/dashboard${qstr(f)}`),
  filters: (f = {}) => req(`/api/filters${qstr(f)}`),
  map: (f = {}) => req(`/api/map${qstr(f)}`),
  substations: (q = '') => req(`/api/network/substations?q=${encodeURIComponent(q)}`),
  tree: (id) => req(`/api/network/substation/${id}/tree`),
  issues: (id) => req(`/api/network/substation/${id}/issues`),
  dtc: (id, kind, page = 1, size = 100) => req(`/api/network/dtc/${id}?page=${page}&page_size=${size}${kind ? `&kind=${encodeURIComponent(kind)}` : ''}`),
  trace: (id) => req(`/api/network/dtc/${id}/trace`),
  feederPoles: (id, page = 1, size = 100) => req(`/api/network/feeder/${id}/poles?page=${page}&page_size=${size}`),
  subPoints: () => req('/api/map/substations'),
  hierarchy: (id) => req(`/api/hierarchy/substation/${id}`),
  htPoles: (fid, page = 1, size = 1000) => req(`/api/hierarchy/feeder/${fid}/ht-poles?page=${page}&page_size=${size}`),
  ltPoles: (did, page = 1, size = 1000) => req(`/api/hierarchy/dtc/${did}/lt-poles?page=${page}&page_size=${size}`),
  search: (q) => req(`/api/search?q=${encodeURIComponent(q)}`),
  pole: (q) => req(`/api/pole?q=${encodeURIComponent(q)}`),
  chat: (message, session_id) => post('/api/chat', { message, session_id }),
  chatStream,
  agents: () => req('/api/agents'),
  agentStats: () => req('/api/agents/stats'),
  agentRuns: () => req('/api/agents/runs'),
  // auth
  login: (username, password) => post('/api/auth/login', { username, password }),
  me: () => req('/api/auth/me'),
  // assets + audited edits
  asset: (id) => req(`/api/asset/${id}`),
  fields: (table) => req(`/api/asset-fields/${table}`),
  preview: (body) => post('/api/edit/preview', body),
  confirm: (pending_id) => post('/api/edit/confirm', { pending_id }),
  cancel: (pending_id) => post('/api/edit/cancel', { pending_id }),
  undo: (txn_id, force = false) => post('/api/edit/undo', { txn_id, force }),
  redo: (txn_id, force = false) => post('/api/edit/redo', { txn_id, force }),
  history: (f = {}) => req(`/api/edit/history${qstr(f)}`),
  // analysis
  connectivity: (kind, id) => req(`/api/analysis/connectivity${qstr({ kind, id, top: 1000 })}`),
  assetTrace: (id) => req(`/api/analysis/trace/${id}`),
  dtcOutgoing: (id) => req(`/api/analysis/dtc/${id}/outgoing`),
  validation: (kind, id) => req(`/api/analysis/validation${qstr({ kind, id })}`),
  gis: (topic, kind, id, extra = {}) => req(`/api/analysis/gis${qstr({ topic, kind, id, limit: 3000, ...extra })}`),
  distance: (a, b) => req(`/api/analysis/distance?a=${a}&b=${b}`),
  compare: (kind, id) => req(`/api/analysis/compare${qstr({ kind, id })}`),
}

// download a table as CSV / Excel (generated by the backend)
export async function exportTable(t, format = 'xlsx', title = 'msedcl_export') {
  const r = await fetch('/api/export', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ columns: t.columns.map(String), rows: t.rows, format, title }) })
  if (!r.ok) throw new Error(`export failed (HTTP ${r.status})`)
  const blob = await r.blob()
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `${title}.${format}`
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 4000)
}
export const fmt = (n) => (n === undefined || n === null ? '–' : Number(n).toLocaleString('en-IN'))
