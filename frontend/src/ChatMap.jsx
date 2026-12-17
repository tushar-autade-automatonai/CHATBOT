import React, { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { api, fmt } from './api.js'
import { plotMap } from './MapView.jsx'
import Schematic from './Schematic.jsx'
import { tileStatus, defaultBase, makeBase } from './basemap.js'

// Live map shown inside a chat answer (same real data and drawing as the Map tab)
export default function ChatMap({ req }) {
  const el = useRef(null)
  const [data, setData] = useState(null)
  const [err, setErr] = useState(null)
  const [view, setView] = useState('diagram')
  const k = req.kinds
  const [offFeeders, setOffFeeders] = useState({})
  const [on, setOn] = useState({ ht: !k || k.includes('HT'), lt: !k || k.includes('LT'), both: true, dtc: true, lines: true })

  useEffect(() => {
    let dead = false
    api.map({ substation_id: req.substation_id, feeder_id: req.feeder_id, dtc_id: req.dtc_id })
      .then((d) => !dead && setData(d)).catch((e) => !dead && setErr(e.message))
    return () => { dead = true }
  }, [req])

  const shown = React.useMemo(() => {
    if (!data) return null
    const keepF = (id) => !offFeeders[id]
    const poles = data.poles.filter((p) => keepF(p.feeder_id))
    const dtcs = data.dtcs.filter((d) => keepF(d.feeder_id))
    const ids = new Set([...poles.map((p) => p.asset_id), ...dtcs.map((d) => d.asset_id), data.substation.asset_id])
    return { ...data, poles, dtcs, lines: data.lines.filter((l) => ids.has(l.from) && ids.has(l.to)) }
  }, [data, offFeeders])

  useEffect(() => {
    if (!data || view !== 'map' || !el.current) return
    const m = L.map(el.current, { preferCanvas: true }).setView([19.75, 75.7], 7)
    let alive = true
    tileStatus().then((st) => { const b = makeBase(defaultBase(st), st); if (b && alive) b.addTo(m) })
    const names = { dtc: {}, feeder: {} }
    data.dtcs.forEach((d) => { names.dtc[d.id] = d.name })
    data.feeders.forEach((f) => { names.feeder[f.id] = f.name })
    plotMap(m, shown, names, { sub: true, dtc: on.dtc, ht: on.ht, lt: on.lt, both: on.both, lines: on.lines, unk: false })
    setTimeout(() => m.invalidateSize(), 100)
    return () => { alive = false; m.remove() }
  }, [shown, view, on])

  if (err) return <div className="muted">Map unavailable: {err}</div>
  if (!data) return <div className="muted">Loading map…</div>
  const st = data.stats
  return (
    <div className="chatmap">
      <div className="viewtabs">
        <button className={view === 'diagram' ? 'on' : ''} onClick={() => setView('diagram')}>📐 Network diagram</button>
        <button className={view === 'map' ? 'on' : ''} onClick={() => setView('map')}>🗺️ Street map</button>
      </div>
      <div className="maptools">
        {[['ht', 'HT poles', '#f97316', st.by_kind.HT], ['lt', 'LT poles', '#10b981', st.by_kind.LT], ['both', 'HT+LT poles', '#14b8a6', st.by_kind['HT+LT']], ['dtc', 'DTCs', '#8b5cf6', st.dtcs], ['lines', 'Connections', '#4aa3ff', st.connections_drawn]].map(([key, label, c, n]) => (
          <label key={key} className="chk"><input type="checkbox" checked={on[key]} onChange={() => setOn({ ...on, [key]: !on[key] })} /><i className="sw" style={{ background: c, borderColor: c }} />{label} ({fmt(n)})</label>
        ))}
      </div>
      {data.feeders.length > 1 && (
        <div className="maptools">
          <b className="muted">Feeders:</b>
          {data.feeders.map((f) => (
            <label key={f.id} className="chk"><input type="checkbox" checked={!offFeeders[f.id]} onChange={() => setOffFeeders({ ...offFeeders, [f.id]: !offFeeders[f.id] })} />{f.name} ({fmt(f.poles)})</label>
          ))}
        </div>
      )}
      {view === 'diagram' ? <Schematic data={shown} on={on} /> : <div ref={el} className="chatmap-host" />}
      <div className="muted chatmap-note">
        {fmt(st.poles_on_map)} / {fmt(st.poles_total)} poles plotted · {fmt(st.connections_drawn)} recorded connections · {fmt(st.orphan_poles)} poles with unknown connection (no line drawn). Orange = HT, green = LT, teal = HT+LT, purple = DTC, red = substation.
      </div>
    </div>
  )
}
