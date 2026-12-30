import React, { useEffect, useState } from 'react'
import { api, fmt } from './api.js'

const CARDS = [['total_agents', 'AI agents'], ['active', 'Active now'], ['completed', 'Completed tasks'], ['failed', 'Failed tasks'],
  ['queries', 'Database queries'], ['issues', 'Data issues detected'], ['awaiting_approval', 'Awaiting approval']]

export default function AgentDashboard({ active }) {
  const [data, setData] = useState(null)
  const [err, setErr] = useState(null)

  useEffect(() => {
    if (!active) return
    let stale = false
    const load = () => Promise.all([api.agents(), api.agentStats(), api.agentRuns()])
      .then(([dir, stats, runs]) => { if (!stale) { setData({ agents: dir.agents, stats, runs: runs.runs }); setErr(null) } })
      .catch((e) => { if (!stale) setErr(e.message) })
    load()
    const t = setInterval(load, 3000)
    return () => { stale = true; clearInterval(t) }
  }, [active])

  if (err && !data) return <div className="empty">{err}</div>
  if (!data) return <div className="empty">Loading…</div>
  const { agents, stats, runs } = data
  const name = (key) => agents.find((a) => a.key === key)?.name || key
  const running = new Set(stats.active)

  return (
    <div>
      {err && <div className="muted">Not refreshing: {err}</div>}
      <div className="cards">
        {CARDS.map(([k, label]) => <div className="card" key={k}>
          <div className="num">{fmt(k === 'active' ? stats.active.length : stats[k])}</div><div className="lbl">{label}</div>
        </div>)}
      </div>
      <p className="muted">Task, query and issue totals cover the last {stats.runs} requests. Approvals are confirmed in the Assistant.</p>

      <h3>Agents</h3>
      <div className="tbl"><div className="tbl-scroll tall"><table>
        <thead><tr><th>Agent</th><th>Status</th><th>Tasks</th><th>Access</th><th>What it does</th></tr></thead>
        <tbody>{agents.map((a) => <tr key={a.key}>
          <td><b>{a.name}</b></td><td>{running.has(a.key) ? '● Working' : 'Idle'}</td><td>{fmt(stats.by_agent[a.key] || 0)}</td>
          <td>{a.writes ? 'Audited writes' : 'Read-only'}</td><td style={{ whiteSpace: 'normal' }}>{a.role}</td>
        </tr>)}</tbody>
      </table></div></div>

      <h3 style={{ marginTop: 18 }}>Execution history</h3>
      {!runs.length ? <div className="muted">No requests yet. Ask something in the Assistant.</div> :
        <div className="tbl"><div className="tbl-scroll tall"><table>
          <thead><tr><th>Time</th><th>Request</th><th>Steps</th><th>Queries</th><th>Issues</th><th>Report</th></tr></thead>
          <tbody>{runs.map((r, i) => <tr key={i}>
            <td>{r.at}</td><td title={r.message} style={{ whiteSpace: 'normal' }}>{r.message}</td>
            <td style={{ whiteSpace: 'normal' }}>{r.steps.map((s) => `${name(s.agent)}${s.status === 'ok' ? '' : ` (${s.status})`}`).join(' → ')}</td>
            <td>{fmt(r.queries)}</td><td>{fmt(r.issues)}</td>
            <td>{(r.files || []).map((f) => <a key={f.name} href={f.url} download>⬇ {f.name.split('.').pop()}</a>)}</td>
          </tr>)}</tbody>
        </table></div></div>}
    </div>
  )
}
