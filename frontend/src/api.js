// All calls go through the FastAPI backend; the browser never sees database credentials.
async function req(path, opts) {
  const r = await fetch(path, opts)
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`)
  return r.json()
}
export const qstr = (f) => {
  const p = Object.entries(f).filter(([, v]) => v !== null && v !== undefined && v !== '')
  return p.length ? '?' + p.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&') : ''
}
export const api = {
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
  chat: (message, session_id) =>
    req('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message, session_id }) }),
}
export const fmt = (n) => (n === undefined || n === null ? '–' : Number(n).toLocaleString('en-IN'))
