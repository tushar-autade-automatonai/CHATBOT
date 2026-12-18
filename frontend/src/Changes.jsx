import React, { useCallback, useEffect, useState } from 'react'
import { api, dataChanged, session } from './api.js'

const show = (v) => (v === null || v === undefined ? '∅' : String(v))
const t16 = (s) => String(s || '').replace('T', ' ').slice(0, 16)

// Complete modification history (audit log) with per-change Undo / Redo and before/after reports.
export default function Changes({ active, onMap }) {
  const [rows, setRows] = useState(null)
  const [err, setErr] = useState(null)
  const [msg, setMsg] = useState(null)
  const [q, setQ] = useState('')
  const [mine, setMine] = useState(false)
  const [open, setOpen] = useState({})
  const user = session.user()

  const load = useCallback(() => {
    const f = { limit: 200 }
    if (mine && user) f.actor = user.username
    if (/^\d+$/.test(q.trim())) f.asset_id = q.trim()
    else if (/^[0-9a-f]{6,}$/i.test(q.trim())) f.txn_id = q.trim()
    else if (q.trim()) f.nin = q.trim()
    api.history(f).then((r) => { setRows(r.changes); setErr(null) }).catch((e) => setErr(e.message))
  }, [q, mine, user?.username])
  useEffect(() => { if (active) load() }, [active, load])
  useEffect(() => {
    const f = () => active && load()
    window.addEventListener('msedcl:data-changed', f)
    return () => window.removeEventListener('msedcl:data-changed', f)
  }, [active, load])

  async function flip(t, kind, force = false) {
    setMsg(null)
    try {
      const r = await (kind === 'undo' ? api.undo(t.txn_id, force) : api.redo(t.txn_id, force))
      setMsg(`${kind === 'undo' ? 'Undone' : 'Redone'}: ${r.summary}${r.forced ? ' (forced over later edits)' : ''}`)
      dataChanged(r)
      load()
    } catch (e) {
      const c = e.detail?.conflicts
      setMsg(e.message + (c ? ' — ' + c.map((x) => `${x.label}: ${Object.entries(x.changed).map(([k, v]) => `${k} is now ${show(v.found)}`).join(', ')}`).join('; ') : ''))
      if (c && user?.role === 'admin' && window.confirm(`${e.message}\n\nForce the ${kind}? This overwrites the later edits (they stay in the history).`)) flip(t, kind, true)
    }
  }
  const canFlip = (t) => user && (user.role === 'admin' || (user.role === 'editor' && t.actor === user.username))
  const report = (fmt) => `/api/edit/report?format=${fmt}` + (mine && user ? `&actor=${user.username}` : '') + (/^\d+$/.test(q.trim()) ? `&asset_id=${q.trim()}` : '')

  return (
    <div className="panel">
      <div className="panel-head">
        <h3>Modification history <span className="muted small">— every confirmed change, reversible</span></h3>
        <div className="row-gap">
          <input className="inp" placeholder="asset id, NIN or change id" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && load()} />
          {user && <label className="muted small"><input type="checkbox" checked={mine} onChange={() => setMine(!mine)} /> only mine</label>}
          <button className="btn sm" onClick={load}>Refresh</button>
          <a className="btn sm" href={report('xlsx')}>⬇ Before/after (Excel)</a>
          <a className="btn sm" href={report('csv')}>⬇ CSV</a>
        </div>
      </div>
      {!user && <div className="pad muted">Sign in as an Editor or Administrator to undo or redo changes. Viewers can read the history.</div>}
      {msg && <div className="pad pv-ok">{msg}</div>}
      {err && <div className="pad pv-err">{err}</div>}
      {rows && rows.length === 0 && <div className="empty">No changes recorded yet.</div>}
      <div className="chg-list">
        {rows?.map((t) => (
          <div key={t.txn_id} className={`chg ${t.state}`}>
            <div className="chg-h" onClick={() => setOpen({ ...open, [t.txn_id]: !open[t.txn_id] })}>
              <code>{t.txn_id.slice(0, 8)}</code>
              <span className={`st st-${t.state}`}>{t.state}</span>
              <span className="chg-s">{t.summary}</span>
              <span className="muted small">{t16(t.created_at)} · {t.actor} ({t.actor_role}) · {t.source}{t.is_bulk ? ' · bulk' : ''}</span>
              <span className="chg-a" onClick={(e) => e.stopPropagation()}>
                {canFlip(t) && t.state === 'applied' && <button className="btn sm" onClick={() => flip(t, 'undo')}>↩ Undo</button>}
                {canFlip(t) && t.state === 'undone' && <button className="btn sm" onClick={() => flip(t, 'redo')}>↪ Redo</button>}
                {t.items.find((i) => i.asset_id) && onMap && <button className="btn sm" onClick={() => onMap({ focus_asset_id: t.items.find((i) => i.asset_id).asset_id, asset_only: true })}>🗺️</button>}
              </span>
            </div>
            {open[t.txn_id] && (
              <div className="chg-b">
                {t.request_text && <div className="muted small">Request: “{t.request_text}”</div>}
                <div className="muted small">Events: {t.events.map((e) => `${e.event} by ${e.actor} ${t16(e.at)}${e.forced ? ' (forced)' : ''}`).join(' → ')}</div>
                {t.backup_file && <div className="muted small">Row backup: {t.backup_file}</div>}
                <table className="chg-t"><thead><tr><th>asset</th><th>table / row</th><th>field</th><th>before</th><th>after</th></tr></thead>
                  <tbody>{t.items.flatMap((it) => Object.keys(it.new_values).map((c) => (
                    <tr key={it.seq + c}><td title={it.label}>{it.asset_id ?? '–'} {it.nin ? <small>{it.nin}</small> : null}</td><td>{it.table_name} #{it.row_pk}</td><td>{c}</td>
                      <td className="old">{show(it.old_values[c])}</td><td className="new">{show(it.new_values[c])}</td></tr>)))}</tbody></table>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}
