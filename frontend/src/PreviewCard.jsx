import React, { useState } from 'react'
import { api, dataChanged, session } from './api.js'

const ROLE_RANK = { viewer: 0, editor: 1, admin: 2 }
const show = (v) => (v === null || v === undefined ? '∅' : String(v))

// Proposed change (old vs new values) with Confirm / Cancel. Nothing is written until Confirm.
export default function PreviewCard({ preview, onDone, compact }) {
  const [state, setState] = useState('pending')      // pending | saving | saved | cancelled | error
  const [msg, setMsg] = useState(null)
  const [all, setAll] = useState(false)
  if (!preview) return null
  const user = session.user()
  const role = user?.role || 'viewer'
  const can = ROLE_RANK[role] >= ROLE_RANK[preview.needs_role || 'editor']
  const rows = all ? preview.changes : preview.changes.slice(0, compact ? 6 : 12)

  async function confirm() {
    setState('saving'); setMsg(null)
    try {
      const r = await api.confirm(preview.pending_id)
      setState('saved'); setMsg(`Saved — change ${r.txn_id.slice(0, 8)} (${r.rows} rows).${r.backup_file ? ' Original rows backed up.' : ''}`)
      dataChanged({ txn_id: r.txn_id, map: r.map })
      onDone?.(r)
    } catch (e) {
      setState('error')
      const stale = e.detail?.stale || e.detail?.conflicts
      setMsg(e.message + (stale ? ' ' + stale.map((s) => s.label).join('; ') : ''))
    }
  }
  async function cancel() {
    await api.cancel(preview.pending_id).catch(() => {})
    setState('cancelled'); setMsg('Cancelled — nothing was changed.')
    onDone?.(null)
  }

  if (preview.blocked) return <div className="pv pv-blocked">⚠️ {preview.blocked}</div>
  return (
    <div className={`pv ${state}`}>
      <div className="pv-h"><span className="pv-tag">{state === 'saved' ? 'SAVED' : state === 'cancelled' ? 'CANCELLED' : 'PREVIEW — NOT SAVED'}</span>{preview.summary}</div>
      <div className="pv-meta">{preview.row_count} row(s) · {preview.field_changes} field change(s){preview.bulk ? ' · bulk (rows backed up)' : ''}</div>
      {preview.warnings?.map((w, i) => <div key={i} className="pv-warn">⚠️ {w}</div>)}
      <div className="pv-tbl">
        <table>
          <thead><tr><th>asset</th><th>field</th><th>current</th><th>new</th></tr></thead>
          <tbody>{rows.map((c, i) => (
            <tr key={i}><td title={c.label}>{c.asset_id ?? `${c.table} #${c.row_id}`}</td><td>{c.field}</td><td className="old">{show(c.old)}</td><td className="new">{show(c.new)}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {preview.changes.length > rows.length && <a onClick={() => setAll(true)}>show all {preview.changes.length} field changes</a>}
      {state === 'pending' || state === 'error' ? (
        <div className="pv-act">
          {can ? <button className="btn ok" onClick={confirm}>Confirm & save</button>
            : <span className="pv-lock">🔒 needs the {preview.needs_role === 'admin' ? 'Administrator' : 'Editor'} role{user ? ` (you are ${role})` : ' — sign in first'}</span>}
          <button className="btn sm" onClick={cancel}>Cancel</button>
        </div>
      ) : state === 'saving' ? <div className="muted">saving…</div> : null}
      {msg && <div className={state === 'error' ? 'pv-err' : 'pv-ok'}>{msg}</div>}
    </div>
  )
}
