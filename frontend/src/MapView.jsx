import React, { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { api, fmt } from './api.js'

// Marker palette (also used by the legend)
const C = { sub: '#ef4444', dtc: '#8b5cf6', ht: '#f97316', lt: '#10b981', both: '#14b8a6', line: '#4aa3ff' }
const esc = (s) => String(s ?? '–').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
const row = (k, v) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`
const pin = (cls, txt) => L.divIcon({ className: '', html: `<div class="mk ${cls}">${txt}</div>`, iconSize: [26, 26], iconAnchor: [13, 13] })

const LAYERS = [
  ['sub', 'Substation', C.sub], ['dtc', 'DTCs', C.dtc], ['ht', 'HT poles', C.ht], ['lt', 'LT poles', C.lt],
  ['both', 'HT+LT poles', C.both], ['lines', 'Connections', C.line], ['unk', 'Unknown-connection poles', '#fff'],
]

export function plotMap(m, data, names, on, old) {
    if (old) Object.values(old).forEach((g) => m.removeLayer(g))
    const g = { sub: L.layerGroup(), dtc: L.layerGroup(), ht: L.layerGroup(), lt: L.layerGroup(), both: L.layerGroup(), lines: L.layerGroup(), unk: L.layerGroup() }
    const pts = []
    const byAsset = {}
    const s = data.substation
    if (s.has_location) {
      pts.push([s.lat, s.lon]); byAsset[s.asset_id] = `Substation ${s.name}`
      L.marker([s.lat, s.lon], { icon: pin('sub', '⚡'), zIndexOffset: 1000 }).bindPopup(
        `<b>${esc(s.name)}</b><table>${row('Type', 'Substation')}${row('Code / NIN', s.nin || s.code)}${row('Voltage', s.voltage_level)}${row('Capacity (MVA)', s.capacity_mva)}` +
        `${row('Region', s.region)}${row('Circle', s.circle)}${row('Division', s.division)}${row('Sub-division', s.sub_division)}${row('BU', s.bu)}${row('Latitude', s.lat)}${row('Longitude', s.lon)}` +
        `${row('Feeders', data.feeders.length)}</table>`).addTo(g.sub)
    }
    for (const d of data.dtcs) {
      if (d.lat == null) continue
      pts.push([d.lat, d.lon]); byAsset[d.asset_id] = `DTC ${d.name}`
      L.marker([d.lat, d.lon], { icon: pin('dtc', '◆') }).bindPopup(
        `<b>${esc(d.name)}</b><table>${row('Type', 'DTC (distribution transformer)')}${row('DTC code', d.code)}${row('NIN', d.nin)}${row('Feeder', names.feeder[d.feeder_id])}${row('Latitude', d.lat)}${row('Longitude', d.lon)}</table>`).addTo(g.dtc)
    }
    const lineCount = {}
    for (const l of data.lines) { lineCount[l.from] = (lineCount[l.from] || 0) + 1; lineCount[l.to] = (lineCount[l.to] || 0) + 1 }
    for (const p of data.poles) {
      pts.push([p.lat, p.lon]); byAsset[p.asset_id] = `Pole ${p.pole_no || p.nin}`
      const k = p.kind === 'HT' ? 'ht' : p.kind === 'HT+LT' ? 'both' : 'lt'
      const col = C[k]
      const unknown = !p.connected
      const popup = `<b>${esc(p.pole_no || p.nin)}</b><table>${row('Type', `${p.kind} pole`)}${row('NIN', p.nin)}${row('Pole number', p.pole_no)}${row('Structure', p.pole_type)}${row('Condition', p.pole_condition)}` +
        `${row('Voltage level', p.voltage_level)}${row('DTC', names.dtc[p.dtc_id] || (p.dtc_id ? `#${p.dtc_id}` : 'none (feeder-direct)'))}${row('Feeder', names.feeder[p.feeder_id])}` +
        `${row('Latitude', p.lat)}${row('Longitude', p.lon)}${row('Connection', unknown ? 'No connection record — unknown' : `Connected (${lineCount[p.asset_id] || 0} line(s) drawn in view)`)}</table>`
      L.circleMarker([p.lat, p.lon], { radius: 4.5, color: '#06101f', weight: 1, fillColor: col, fillOpacity: 0.95 }).bindPopup(popup).addTo(g[k])
      if (unknown) L.circleMarker([p.lat, p.lon], { radius: 8, color: '#ff4d4d', weight: 2, fill: false }).bindPopup(popup).addTo(g.unk)
    }
    for (const l of data.lines) {
      L.polyline([l.a, l.b], { color: C.line, weight: 2, opacity: 0.75 })
        .bindPopup(`<b>Recorded connection</b><table>${row('From', byAsset[l.from])}${row('To', byAsset[l.to])}${row('Record id', l.id)}</table>`).addTo(g.lines)
    }
    Object.entries(g).forEach(([k, lg]) => on[k] && lg.addTo(m))
    if (pts.length) m.fitBounds(L.latLngBounds(pts).pad(0.08), { maxZoom: 17 })
    return g
}

export default function MapView({ request, active }) {
  const el = useRef(null)
  const map = useRef(null)
  const groups = useRef({})
  const [subs, setSubs] = useState([])
  const [sel, setSel] = useState({ substation_id: null, feeder_id: null, dtc_id: null })
  const [data, setData] = useState(null)
  const [base, setBase] = useState(null) // substation-wide data: feeder / DTC dropdown options
  const [on, setOn] = useState({ sub: true, dtc: true, ht: true, lt: true, both: true, lines: true, unk: false })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)

  useEffect(() => { api.substations().then((r) => setSubs(r)).catch((e) => setErr(e.message)) }, [])

  // map instance (canvas renderer: thousands of poles stay responsive)
  useEffect(() => {
    map.current = L.map(el.current, { preferCanvas: true, zoomControl: true }).setView([19.75, 75.7], 7)
    const mm = map.current
    import('./basemap.js').then(({ tileStatus, defaultBase, makeBase }) => tileStatus().then((st) => { const b = makeBase(defaultBase(st), st); if (b && map.current === mm) b.addTo(mm) }))
    return () => { map.current.remove(); map.current = null }
  }, [])
  useEffect(() => { if (active && map.current) setTimeout(() => map.current.invalidateSize(), 80) }, [active])

  // a request from the chat (or the dashboard) selects a scope
  useEffect(() => {
    if (request?.substation_id) setSel({ substation_id: request.substation_id, feeder_id: request.feeder_id || null, dtc_id: request.dtc_id || null })
  }, [request])

  useEffect(() => {
    if (!sel.substation_id) return
    let dead = false
    setBusy(true); setErr(null)
    api.map(sel).then((d) => {
      if (dead) return
      setData(d)
      if (d.scope === 'substation') setBase(d)
      else if (base?.substation.id !== d.substation.id) api.map({ substation_id: d.substation.id }).then((b) => !dead && setBase(b)).catch(() => {})
    }).catch((e) => !dead && setErr(e.message)).finally(() => !dead && setBusy(false))
    return () => { dead = true }
  }, [sel])

  const names = useMemo(() => {
    const dtc = {}, feeder = {}
    for (const d of (base?.dtcs || []).concat(data?.dtcs || [])) dtc[d.id] = d.name
    for (const f of (base?.feeders || []).concat(data?.feeders || [])) feeder[f.id] = f.name
    return { dtc, feeder }
  }, [base, data])

  // draw
  useEffect(() => {
    const m = map.current
    if (!m || !data) return
    groups.current = plotMap(m, data, names, on, groups.current)
  }, [data, names])

  useEffect(() => {
    const m = map.current
    Object.entries(groups.current).forEach(([k, lg]) => (on[k] ? !m.hasLayer(lg) && lg.addTo(m) : m.hasLayer(lg) && m.removeLayer(lg)))
  }, [on])

  const feeders = base?.feeders || []
  const dtcs = (base?.dtcs || []).filter((d) => !sel.feeder_id || d.feeder_id === sel.feeder_id)
  const st = data?.stats
  const qs = sel.substation_id ? `&substation=${sel.substation_id}${sel.feeder_id ? `&feeder=${sel.feeder_id}` : ''}` : ''

  return (
    <div className="mapview">
      <div className="d-bar">
        <div className="d-pick">
          <select value={sel.substation_id || ''} onChange={(e) => { setBase(null); setSel({ substation_id: Number(e.target.value) || null, feeder_id: null, dtc_id: null }) }}>
            <option value="">Select substation…</option>
            {subs.map((s) => <option key={s.id} value={s.id}>{s.name} — {s.feeders} feeders, {s.dtcs} DTCs</option>)}
          </select>
          <select value={sel.feeder_id || ''} disabled={!sel.substation_id} onChange={(e) => setSel({ ...sel, feeder_id: Number(e.target.value) || null, dtc_id: null })}>
            <option value="">All feeders</option>
            {feeders.map((f) => <option key={f.id} value={f.id}>{f.name} ({f.poles} poles)</option>)}
          </select>
          <select value={sel.dtc_id || ''} disabled={!sel.substation_id} onChange={(e) => setSel({ ...sel, dtc_id: Number(e.target.value) || null })}>
            <option value="">All DTCs</option>
            {dtcs.map((d) => <option key={d.id} value={d.id}>{d.name} · {d.code}</option>)}
          </select>
        </div>
        <div className="d-actions">
          {sel.substation_id && <>
            <a className="btn sm" href={`/api/report?format=xlsx&include_poles=true${qs}`}>⬇ Excel</a>
            <a className="btn sm" href={`/api/report?format=pdf${qs}`}>⬇ PDF</a>
          </>}
        </div>
      </div>
      <div className="maptools">
        {LAYERS.map(([k, label, col]) => (
          <label key={k} className="chk"><input type="checkbox" checked={on[k]} onChange={() => setOn({ ...on, [k]: !on[k] })} /><i className="sw" style={{ background: k === 'unk' ? 'transparent' : col, borderColor: k === 'unk' ? '#ff4d4d' : col }} />{label}</label>
        ))}
        {busy && <span className="muted">loading…</span>}
        {err && <span style={{ color: 'var(--red)' }}>{err}</span>}
      </div>
      <div className="mapbox">
        <div ref={el} className="leaflet-host" />
        {!sel.substation_id && <div className="map-hint">Select a substation (or ask the assistant to “show the map of …”) to plot its real asset locations.</div>}
        {st && (
          <div className="map-stats">
            <b>{data.scope === 'dtc' ? 'DTC' : data.scope === 'feeder' ? 'Feeder' : 'Substation'} map</b>
            <span>{fmt(st.poles_on_map)} / {fmt(st.poles_total)} poles plotted</span>
            <span>{fmt(st.dtcs - st.dtcs_without_coordinates)} / {fmt(st.dtcs)} DTCs located</span>
            <span>{fmt(st.connections_drawn)} recorded connections drawn</span>
            <span className="warn">{fmt(st.orphan_poles)} poles: connection unknown</span>
            {st.truncated && <span className="warn">showing first {fmt(st.poles_on_map)} poles</span>}
            {!data.substation.has_location && <span className="warn">substation has no coordinates</span>}
          </div>
        )}
        <div className="legend map-legend">
          <span><i className="sw round" style={{ background: C.sub }} />Substation</span><span><i className="sw dia" style={{ background: C.dtc }} />DTC</span>
          <span><i className="sw round" style={{ background: C.ht }} />HT pole</span><span><i className="sw round" style={{ background: C.lt }} />LT pole</span>
          <span><i className="sw round" style={{ background: C.both }} />HT+LT</span><span><i className="sw ln" style={{ background: C.line }} />recorded connection</span>
          <span>No line = connection unknown (never inferred from distance)</span>
        </div>
      </div>
    </div>
  )
}
