import React, { useEffect, useState } from 'react'
import { api, fmt, qstr } from './api.js'

const LEVELS = [['region', 'Region'], ['zone', 'Zone'], ['circle', 'Circle'], ['division', 'Division'], ['sub_division', 'Subdivision'], ['bu', 'BU'], ['substation', 'Substation'], ['feeder', 'Feeder']]

const Card = ({ ico, num, label, hint, tone }) => (
  <div className={`card c-${tone}`}><div className="ci">{ico}</div><div className="num">{fmt(num)}</div><div className="lbl">{label}</div><div className="hint">{hint}</div></div>
)

function Bars({ title, rows, label, value, sub, onClick, action }) {
  const max = Math.max(1, ...rows.map((r) => r[value]))
  return (
    <div className="panel">
      <div className="panel-head"><h3>{title}</h3></div>
      <div className="bars">
        {rows.map((r, i) => (
          <div key={i} className={`bar-row ${onClick ? 'click' : ''}`} onClick={() => onClick?.(r)}>
            <div className="bar-label" title={r[label]}>{r[label]}{sub && <small>{sub(r)}</small>}</div>
            <div className="bar-track"><div className="bar-fill" style={{ width: `${(r[value] / max) * 100}%` }} /></div>
            <div className="bar-val">{fmt(r[value])}</div>
            {action && <button className="btn sm" title="Show on map" onClick={(e) => { e.stopPropagation(); action(r) }}>🗺️</button>}
          </div>
        ))}
        {!rows.length && <div className="muted pad">No data.</div>}
      </div>
    </div>
  )
}

export default function Dashboard({ onOpen, onMap }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState(null)
  const [f, setF] = useState({})
  const [opts, setOpts] = useState({})
  useEffect(() => { api.dashboard(f).then(setD).catch((e) => setErr(e.message)) }, [f])
  useEffect(() => { api.filters(f).then(setOpts).catch(() => {}) }, [f])
  const pick = (key, v) => {   // changing a level clears the levels below it
    const i = LEVELS.findIndex((l) => l[0] === key), n = {}
    LEVELS.slice(0, i).forEach(([k]) => { if (f[k]) n[k] = f[k] })
    if (v) n[key] = v
    setF(n)
  }
  const active = Object.keys(f).length > 0
  if (err) return <div className="empty">Could not load the dashboard: {err}</div>
  if (!d) return <div className="empty">Loading live statistics…</div>
  const t = d.totals
  const total = d.poles_connected + d.poles_disconnected
  const pct = total ? Math.round((d.poles_connected / total) * 100) : 0
  return (
    <div className="dash">
      <div className="eyebrow">Live from the database</div>
      <h2 className="title">Network overview</h2>
      <div className="panel filters">
        {LEVELS.map(([k, label]) => (
          <label key={k}>{label}
            <select value={f[k] || ''} onChange={(e) => pick(k, e.target.value)}>
              <option value="">All ({(opts[k] || []).length}{(opts[k] || []).length >= 500 ? '+' : ''})</option>
              {(opts[k] || []).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
          </label>
        ))}
        <div className="frow">
          {active && <button className="btn sm" onClick={() => setF({})}>Clear filters</button>}
          <a className="btn sm" href={`/api/report${qstr({ ...f, format: 'xlsx', include_poles: f.substation || f.feeder ? 'true' : '' })}`}>⬇ Excel</a>
          <a className="btn sm" href={`/api/report${qstr({ ...f, format: 'pdf' })}`}>⬇ PDF</a>
        </div>
      </div>
      {active && <p className="muted pad">Filtered view — Excel includes the pole list when a substation or feeder is chosen.</p>}
      <div className="cards">
        <Card ico="🏭" num={t.substations} label="Substations" hint={t.substations_with_network !== undefined ? `${t.substations_with_network} with network data` : 'matching filters'} tone="blue" />
        <Card ico="🔌" num={t.feeders} label="Feeders" hint="live (not deleted)" tone="green" />
        <Card ico="🔋" num={t.dtcs} label="DTCs" hint="distribution transformers" tone="purple" />
        <Card ico="⚡" num={t.ht_poles} label="HT poles" hint={`${fmt(t.ht_lt_poles)} shared HT+LT`} tone="orange" />
        <Card ico="💡" num={t.lt_poles} label="LT poles" hint={`${fmt(t.unspecified_poles)} unspecified type`} tone="green" />
      </div>
      <div className="panel">
        <div className="panel-head"><h3>Connected vs disconnected poles</h3><span className="muted">{pct}% connected{t.connections !== undefined ? ` · ${fmt(t.connections)} connections · ${fmt(t.deleted_connections)} deleted` : ''}</span></div>
        <div className="split">
          <div className="split-a" style={{ width: `${pct}%` }}>{fmt(d.poles_connected)} connected</div>
          <div className="split-b" style={{ width: `${100 - pct}%` }}>{fmt(d.poles_disconnected)} orphan</div>
        </div>
        <p className="muted pad">Orphan = pole with zero incoming and zero outgoing connections. Poles at deleted sites are excluded ({fmt(t.poles)} active poles).</p>
      </div>
      <div className="grid2">
        <Bars title="Poles by substation" rows={d.by_substation} label="name" value="poles" sub={(r) => `${r.feeders} feeders · ${r.dtcs} DTCs`} onClick={(r) => onOpen(r.id, r.name)} action={(r) => onMap({ substation_id: r.id, name: r.name })} />
        <Bars title="Poles by feeder" rows={d.by_feeder} label="name" value="poles" sub={(r) => `${r.dtcs} DTCs`} />
        <Bars title="Poles by DTC (top 12)" rows={d.by_dtc} label="name" value="poles" sub={(r) => r.feeder || ''} />
        {d.asset_types && <Bars title="Assets by type" rows={d.asset_types} label="type" value="n" />}
      </div>
    </div>
  )
}
