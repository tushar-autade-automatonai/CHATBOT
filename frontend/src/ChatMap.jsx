import React, { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { api, fmt } from './api.js'
import { plotMap } from './MapView.jsx'
import Schematic from './Schematic.jsx'

// Live map shown inside a chat answer (same real data and drawing as the Map tab)
export default function ChatMap({ req }) {
  const el = useRef(null)
  const [data, setData] = useState(null)
  const [err, setErr] = useState(null)
  const [view, setView] = useState('diagram')

  useEffect(() => {
    let dead = false
    api.map({ substation_id: req.substation_id, feeder_id: req.feeder_id, dtc_id: req.dtc_id })
      .then((d) => !dead && setData(d)).catch((e) => !dead && setErr(e.message))
    return () => { dead = true }
  }, [req])

  useEffect(() => {
    if (!data || view !== 'map' || !el.current) return
    const m = L.map(el.current, { preferCanvas: true }).setView([19.75, 75.7], 7)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '&copy; OpenStreetMap contributors' }).addTo(m)
    const names = { dtc: {}, feeder: {} }
    data.dtcs.forEach((d) => { names.dtc[d.id] = d.name })
    data.feeders.forEach((f) => { names.feeder[f.id] = f.name })
    plotMap(m, data, names, { sub: true, dtc: true, ht: true, lt: true, both: true, lines: true, unk: false })
    setTimeout(() => m.invalidateSize(), 100)
    return () => m.remove()
  }, [data, view])

  if (err) return <div className="muted">Map unavailable: {err}</div>
  if (!data) return <div className="muted">Loading map…</div>
  const st = data.stats
  return (
    <div className="chatmap">
      <div className="viewtabs">
        <button className={view === 'diagram' ? 'on' : ''} onClick={() => setView('diagram')}>📐 Network diagram</button>
        <button className={view === 'map' ? 'on' : ''} onClick={() => setView('map')}>🗺️ Street map</button>
      </div>
      {view === 'diagram' ? <Schematic data={data} /> : <div ref={el} className="chatmap-host" />}
      <div className="muted chatmap-note">
        {fmt(st.poles_on_map)} / {fmt(st.poles_total)} poles plotted · {fmt(st.connections_drawn)} recorded connections · {fmt(st.orphan_poles)} poles with unknown connection (no line drawn). Orange = HT, green = LT, teal = HT+LT, purple = DTC, red = substation.
      </div>
    </div>
  )
}
