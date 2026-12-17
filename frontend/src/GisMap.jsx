import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { api, fmt } from './api.js'
import { tileStatus, defaultBase, makeBase } from './basemap.js'

// GIS view of the live network. Every point is an asset's own recorded coordinate; every line is a live asset_connections
// record. Tiles come from the backend's local cache (/tiles/...), so the map also works offline.

export const FEEDER_COLORS = ['#38bdf8', '#f472b6', '#facc15', '#a78bfa', '#fb7185', '#2dd4bf', '#fb923c', '#60a5fa', '#e879f9', '#a3e635', '#f87171', '#c084fc']
const SYM = { sub: '#ef4444', subOff: '#7f1d1d', ht: '#f97316', both: '#eab308', lt: '#22c55e', dtc: '#a855f7', ltLine: '#4ade80', ugHt: '#f472b6', ugLt: '#67e8f9', equip: '#06b6d4', unk: '#ff4d4d', sel: '#fde047' }
const esc = (s) => String(s ?? '–').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
const kindKey = (k) => (k === 'HT' ? 'ht' : k === 'HT+LT' ? 'both' : 'lt')
const popupHtml = (info) => `<div class="gp"><div class="gp-t">${esc(info.type)}</div><b>${esc(info.title)}</b><table>${info.rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('')}</table>${info.extra || ''}</div>`
const subIcon = L.divIcon({ className: '', html: '<div class="gis-sub">⚡</div>', iconSize: [28, 28], iconAnchor: [14, 14] })
const eqIcon = L.divIcon({ className: '', html: '<div class="gis-eq"></div>', iconSize: [12, 12], iconAnchor: [6, 6] })
const dtcIcon = L.divIcon({ className: '', html: '<div class="gis-dtc"><i></i></div>', iconSize: [18, 16], iconAnchor: [9, 11] })

const LAYERS = [
  ['subs', 'Substations', 'sq', SYM.sub], ['htline', 'HT lines (feeder colour)', 'ln', '#38bdf8'], ['ht', 'HT poles', 'c', SYM.ht],
  ['both', 'HT+LT poles', 'c', SYM.both], ['dtc', 'DTCs', 'tri', SYM.dtc], ['lt', 'LT poles', 'cs', SYM.lt],
  ['ltline', 'LT lines', 'ln', SYM.ltLine], ['ugline', 'Underground cables (dashed)', 'dash', SYM.ugHt],
  ['equip', 'Pillars, RMUs, switches, cable points', 'dia', SYM.equip], ['unk', 'No connection record', 'ring', SYM.unk],
]

function Swatch({ shape, color }) {
  if (shape === 'dash') return <i className="gsw dash" style={{ borderTopColor: color }} />
  if (shape === 'tri') return <i className="gsw tri" style={{ borderBottomColor: color }} />
  return <i className={`gsw ${shape}`} style={shape === 'ring' ? { borderColor: color } : { background: color }} />
}

// ---------------------------------------------------------------- hierarchy tree (left panel)
function Row({ depth = 0, open, onToggle, color, label, meta, onClick, active, check, children }) {
  return (
    <>
      <div className={`tr ${active ? 'on' : ''}`} style={{ paddingLeft: 6 + depth * 14 }}>
        {onToggle ? <button className="tw" onClick={onToggle}>{open ? '▾' : '▸'}</button> : <span className="tw" />}
        {check}
        {color && <i className="tdot" style={{ background: color }} />}
        <span className="tl" onClick={onClick} title={typeof label === 'string' ? label : undefined}>{label}</span>
        {meta && <span className="tm">{meta}</span>}
      </div>
      {open && children}
    </>
  )
}

function DtcNode({ d, depth, focus, selKey }) {
  const [open, setOpen] = useState(false)
  const [lt, setLt] = useState(null)
  const toggle = () => {
    if (!open && !lt) api.ltPoles(d.id).then(setLt).catch(() => setLt({ poles: [], error: true }))
    setOpen(!open)
  }
  return (
    <Row depth={depth} open={open} onToggle={toggle} color={SYM.dtc} active={selKey === `dtc:${d.id}`}
      label={<>DTC <b>{d.name}</b> <small>{d.code}</small></>} meta={`${fmt(d.lt_poles)} LT`}
      onClick={() => focus({ dtc_id: d.id })}>
      {!lt && <div className="tr muted" style={{ paddingLeft: 20 + depth * 14 }}>loading…</div>}
      {lt?.error && <div className="tr muted" style={{ paddingLeft: 20 + depth * 14 }}>could not load poles</div>}
      {lt && !lt.error && lt.poles.length === 0 && <div className="tr muted" style={{ paddingLeft: 20 + depth * 14 }}>no LT poles assigned</div>}
      {lt?.poles?.map((p) => (
        <Row key={p.asset_id} depth={depth + 1} color={p.kind === 'HT+LT' ? SYM.both : SYM.lt} active={selKey === `a:${p.asset_id}`}
          label={p.nin || p.pole_no} meta={p.connections ? '' : 'no conn.'} onClick={() => focus({ asset_id: p.asset_id })} />
      ))}
    </Row>
  )
}

function FeederNode({ f, color, visible, setVisible, focus, selKey }) {
  const [open, setOpen] = useState(false)
  const [htOpen, setHtOpen] = useState(false)
  const [dtcOpen, setDtcOpen] = useState(false)
  const [ht, setHt] = useState(null)
  const loadHt = () => {
    if (!htOpen && !ht) api.htPoles(f.id).then(setHt).catch(() => setHt({ poles: [], error: true }))
    setHtOpen(!htOpen)
  }
  const dtcById = useMemo(() => Object.fromEntries(f.dtcs.map((d) => [d.id, d])), [f])
  const linked = f.dtcs.filter((d) => d.fed_by_ht_poles.length)
  const unlinked = f.dtcs.filter((d) => !d.fed_by_ht_poles.length)
  return (
    <Row depth={1} open={open} onToggle={() => setOpen(!open)} color={color} active={selKey === `f:${f.id}`}
      check={<input type="checkbox" checked={visible} onChange={() => setVisible(!visible)} title="show / hide on map" />}
      label={<b>{f.name}</b>} meta={`${fmt(f.ht_poles)} HT · ${f.dtc_count} DTC · ${fmt(f.lt_poles_on_dtcs)} LT`}
      onClick={() => focus({ feeder_id: f.id })}>
      <Row depth={2} open={htOpen} onToggle={loadHt} color={SYM.ht} label={`HT poles (${fmt(f.ht_poles)})`}
        meta={`${f.ht_poles_feeding_dtcs} feed DTCs`} onClick={loadHt}>
        {!ht && <div className="tr muted" style={{ paddingLeft: 48 }}>loading…</div>}
        {ht?.poles?.map((p) => (
          <HtPoleNode key={p.asset_id} p={p} dtcById={dtcById} focus={focus} selKey={selKey} />
        ))}
        {ht && ht.total > ht.poles.length && <div className="tr muted" style={{ paddingLeft: 48 }}>showing {ht.poles.length} of {fmt(ht.total)}</div>}
      </Row>
      <Row depth={2} open={dtcOpen} onToggle={() => setDtcOpen(!dtcOpen)} color={SYM.dtc} label={`DTCs (${f.dtc_count})`}
        meta={`${linked.length} linked to an HT pole`} onClick={() => setDtcOpen(!dtcOpen)}>
        {linked.map((d) => <DtcNode key={d.id} d={d} depth={3} focus={focus} selKey={selKey} />)}
        {unlinked.length > 0 && <div className="tr sub-h" style={{ paddingLeft: 48 }}>No HT-pole link recorded ({unlinked.length})</div>}
        {unlinked.map((d) => <DtcNode key={d.id} d={d} depth={3} focus={focus} selKey={selKey} />)}
      </Row>
      {f.lt_poles_without_dtc > 0 && <Row depth={2} color={SYM.lt} label={`LT poles without a DTC (${fmt(f.lt_poles_without_dtc)})`} />}
    </Row>
  )
}

function HtPoleNode({ p, dtcById, focus, selKey }) {
  const [open, setOpen] = useState(false)
  const fed = p.feeds_dtcs || []
  return (
    <Row depth={3} open={open} onToggle={fed.length ? () => setOpen(!open) : null} color={p.kind === 'HT+LT' ? SYM.both : SYM.ht}
      active={selKey === `a:${p.asset_id}`} label={p.nin || p.pole_no} meta={fed.length ? `→ ${fed.length} DTC` : (p.connections ? '' : 'no conn.')}
      onClick={() => focus({ asset_id: p.asset_id })}>
      {fed.map((x) => dtcById[x.id]
        ? <DtcNode key={x.id} d={dtcById[x.id]} depth={4} focus={focus} selKey={selKey} />
        : <Row key={x.id} depth={4} color={SYM.dtc} label={`DTC ${x.name} (other feeder)`} onClick={() => focus({ dtc_id: x.id })} />)}
    </Row>
  )
}

// ---------------------------------------------------------------- main component
export default function GisMap({ request, active }) {
  const el = useRef(null)
  const map = useRef(null)
  const groups = useRef({})
  const tiles = useRef(null)
  const idx = useRef({ asset: {}, dtc: {}, feeder: {} })
  const selRing = useRef(null)
  const pending = useRef(null)
  const fitted = useRef(null)
  const [overview, setOverview] = useState(null)
  const [sid, setSid] = useState(null)
  const [data, setData] = useState(null)
  const [hier, setHier] = useState(null)
  const [on, setOn] = useState({ subs: true, htline: true, ltline: true, ht: true, both: true, dtc: true, lt: true, ugline: true, equip: true, unk: false })
  const [offF, setOffF] = useState({})
  const [base, setBase] = useState(null)
  const [tst, setTst] = useState(null)
  const [sel, setSel] = useState(null)       // {key, info}
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [cursor, setCursor] = useState(null)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState([])
  const [tileMiss, setTileMiss] = useState(0)

  // ---- map instance, panes (lines under points), base layer
  useEffect(() => {
    const m = L.map(el.current, { preferCanvas: true, zoomControl: false }).setView([19.4, 76.3], 7)
    L.control.zoom({ position: 'bottomright' }).addTo(m)
    L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(m)
    m.createPane('gLines').style.zIndex = 410
    m.createPane('gPoints').style.zIndex = 420
    m.createPane('gSel').style.zIndex = 640
    groups.current.rLines = L.canvas({ pane: 'gLines' })
    groups.current.rPts = L.canvas({ pane: 'gPoints', tolerance: 3 })
    for (const k of ['subs', 'htline', 'ltline', 'ugline', 'equip', 'ht', 'both', 'lt', 'unk', 'dtc', 'sub1']) groups.current[k] = L.layerGroup().addTo(m)
    tileStatus().then((st) => { setTst(st); setBase(defaultBase(st)) })
    m.on('mousemove', (e) => setCursor([e.latlng.lat, e.latlng.lng]))
    map.current = m
    return () => { m.remove(); map.current = null }
  }, [])
  useEffect(() => { if (active && map.current) setTimeout(() => map.current.invalidateSize(), 80) }, [active])
  useEffect(() => {
    const m = map.current
    if (!m || !base) return
    if (tiles.current) m.removeLayer(tiles.current)
    tiles.current = makeBase(base, tst)
    if (tiles.current) {
      tiles.current.on?.('tileerror', () => setTileMiss((n) => n + 1))
      tiles.current.addTo(m)
    }
  }, [base, tst])

  // ---- selection: highlight ring + info card + popup
  const select = useCallback((key, info, ll, layer, zoom) => {
    const m = map.current
    if (!m) return
    if (selRing.current) m.removeLayer(selRing.current)
    if (ll) {
      selRing.current = L.circleMarker(ll, { pane: 'gSel', radius: 13, color: SYM.sel, weight: 3, fill: false, interactive: false }).addTo(m)
      if (zoom) m.flyTo(ll, Math.max(m.getZoom(), zoom), { duration: 0.6 })
      if (layer) setTimeout(() => layer.openPopup(), zoom ? 650 : 0)
    }
    setSel({ key, info })
  }, [])

  // ---- overview layer: every located substation
  useEffect(() => {
    api.subPoints().then((r) => {
      setOverview(r)
      const g = groups.current.subs
      for (const s of r.substations) {
        const info = { type: 'Substation', title: s.name, rows: [['Code', s.code], ['Voltage', s.voltage_level], ['Network data', s.has_network ? 'feeders / DTCs / poles recorded' : 'no feeders, DTCs or poles recorded'], ['Latitude', s.lat], ['Longitude', s.lon]],
          extra: s.has_network ? `<button class="gp-btn" data-open-sub="${s.id}">Open network ▸</button>` : '' }
        const mk = L.circleMarker([s.lat, s.lon], { renderer: groups.current.rPts, radius: s.has_network ? 7 : 3.5, color: '#fff', weight: s.has_network ? 2 : 0.6,
          fillColor: s.has_network ? SYM.sub : SYM.subOff, fillOpacity: 0.95 })
          .bindPopup(popupHtml(info)).bindTooltip(s.name, { direction: 'top', offset: [0, -6] })
        mk.on('click', () => select(`s:${s.id}`, info, [s.lat, s.lon], null, 0))
        mk.addTo(g)
      }
    }).catch((e) => setErr(e.message))
    const m = map.current
    const onOpen = (e) => {
      const b = e.popup.getElement()?.querySelector('[data-open-sub]')
      if (b) b.onclick = () => { m.closePopup(); setSid(Number(b.dataset.openSub)) }
    }
    m.on('popupopen', onOpen)
    return () => m.off('popupopen', onOpen)
  }, [select])

  // ---- chat / dashboard request -> scope + focus
  useEffect(() => {
    if (!request?.substation_id) return
    pending.current = { feeder_id: request.feeder_id, dtc_id: request.dtc_id, asset_id: request.focus_asset_id }
    if (request.substation_id === sid && data) applyFocus(pending.current)
    else setSid(request.substation_id)
  }, [request])

  // ---- load substation network + hierarchy
  useEffect(() => {
    if (!sid) { setData(null); setHier(null); return }
    let dead = false
    setBusy(true); setErr(null); setOffF({})
    Promise.all([api.map({ substation_id: sid }), api.hierarchy(sid)])
      .then(([d, h]) => { if (!dead) { setData(d); setHier(h) } })
      .catch((e) => !dead && setErr(e.message)).finally(() => !dead && setBusy(false))
    return () => { dead = true }
  }, [sid])

  const fcolor = useMemo(() => Object.fromEntries((data?.feeders || []).map((f, i) => [f.id, FEEDER_COLORS[i % FEEDER_COLORS.length]])), [data])
  const names = useMemo(() => ({
    f: Object.fromEntries((data?.feeders || []).map((f) => [f.id, f.name])),
    d: Object.fromEntries((data?.dtcs || []).map((d) => [d.id, `${d.name} (${d.code})`])),
  }), [data])

  // ---- draw the substation network
  useEffect(() => {
    const m = map.current
    const G = groups.current
    for (const k of ['htline', 'ltline', 'ugline', 'equip', 'ht', 'both', 'lt', 'unk', 'dtc', 'sub1']) G[k].clearLayers()
    idx.current = { asset: {}, dtc: {}, feeder: {} }
    if (!m || !data) return
    const vis = (fid) => !fid || !offF[fid]
    const label = {}
    const s = data.substation
    if (s.has_location) {
      const info = { type: 'Substation', title: s.name, rows: [['Code / NIN', s.nin || s.code], ['Voltage', s.voltage_level], ['Capacity (MVA)', s.capacity_mva],
        ['Circle', s.circle], ['Division', s.division], ['Sub-division', s.sub_division], ['BU', s.bu], ['Feeders', data.feeders.length],
        ['DTCs', data.stats.dtcs], ['Poles', fmt(data.stats.poles_total)], ['Latitude', s.lat], ['Longitude', s.lon]] }
      const mk = L.marker([s.lat, s.lon], { icon: subIcon, zIndexOffset: 1000 }).bindPopup(popupHtml(info))
      mk.on('click', () => select(`s:${s.id}`, info, [s.lat, s.lon]))
      mk.addTo(G.sub1)
      idx.current.asset[s.asset_id] = { ll: [s.lat, s.lon], layer: mk, info, key: `s:${s.id}` }
      label[s.asset_id] = `Substation ${s.name}`
    }
    const deg = {}
    for (const l of data.lines) { deg[l.from] = (deg[l.from] || 0) + 1; deg[l.to] = (deg[l.to] || 0) + 1 }
    for (const p of data.poles) label[p.asset_id] = `${p.kind} pole ${p.nin || p.pole_no}`
    for (const d of data.dtcs) label[d.asset_id] = `DTC ${d.name}`
    for (const d of data.dtcs) {
      if (d.lat == null || !vis(d.feeder_id)) continue
      const info = { type: 'DTC (distribution transformer)', title: d.name, rows: [['DTC code', d.code], ['NIN', d.nin], ['Feeder', names.f[d.feeder_id]],
        ['Fed by HT pole', d.fed_by.map((a) => label[a]?.replace(/^.*pole /, '')).join(', ') || 'no recorded connection'],
        ['LT poles', fmt(data.poles.filter((p) => p.dtc_id === d.id && p.kind !== 'HT').length)], ['Latitude', d.lat], ['Longitude', d.lon]] }
      const mk = L.marker([d.lat, d.lon], { icon: dtcIcon, zIndexOffset: 500 }).bindPopup(popupHtml(info))
      mk.on('click', () => select(`dtc:${d.id}`, info, [d.lat, d.lon]))
      mk.addTo(G.dtc)
      idx.current.dtc[d.id] = d.asset_id
      idx.current.asset[d.asset_id] = { ll: [d.lat, d.lon], layer: mk, info, key: `dtc:${d.id}` }
    }
    for (const e of data.equipment || []) {
      label[e.asset_id] = `${e.type} ${e.nin || ''}`.trim()
      if (!vis(e.feeder_id)) continue
      const info = { type: e.type, title: e.nin || `asset #${e.asset_id}`, rows: [['Asset type', e.type_code], ['NIN', e.nin],
        ['Feeder', names.f[e.feeder_id] || 'not recorded'], ['Latitude', e.lat], ['Longitude', e.lon]] }
      const mk = (e.type_code === 'POLE'                 // dummy pole asset = cable route point: small dot
        ? L.circleMarker([e.lat, e.lon], { renderer: G.rPts, radius: 2.8, color: '#0b1220', weight: 1, fillColor: SYM.equip, fillOpacity: 1 })
        : L.marker([e.lat, e.lon], { icon: eqIcon, zIndexOffset: 300 })).bindPopup(popupHtml(info))
      mk.on('click', () => select(`a:${e.asset_id}`, info, [e.lat, e.lon]))
      mk.addTo(G.equip)
      idx.current.asset[e.asset_id] = { ll: [e.lat, e.lon], layer: mk, info, key: `a:${e.asset_id}` }
    }
    for (const l of data.lines) {
      if (!vis(l.feeder_id)) continue
      const ht = l.kind === 'HT'
      const ug = l.underground
      const style = ug ? { renderer: G.rLines, color: ht ? SYM.ugHt : SYM.ugLt, weight: ht ? 3.4 : 2.4, opacity: 0.95, dashArray: '7 5' }
        : ht ? { renderer: G.rLines, color: fcolor[l.feeder_id] || '#38bdf8', weight: 3.2, opacity: 0.9 }
        : { renderer: G.rLines, color: l.kind === 'LT' ? SYM.ltLine : '#94a3b8', weight: 1.6, opacity: 0.75 }
      const c = l.cable || {}
      const rows = [['From', label[l.from]], ['To', label[l.to]], ['Laying', ug ? 'Underground' : 'Overhead'], ['Connection type', l.type],
        ['Voltage (kV)', l.kv], ['Feeder', names.f[l.feeder_id]], ['Cable', [c.cable_type, c.cable_size, c.cores && `${c.cores} core`, c.insulation_type].filter(Boolean).join(' · ')],
        ['Section length (m)', c.section_length], ['Record id', l.id]].filter(([, v]) => v != null && v !== '')
      L.polyline([l.a, l.b], style)
        .bindPopup(`<div class="gp"><div class="gp-t">${ug ? 'Underground ' : ''}${ht ? 'HT' : 'LT'} connection (recorded)</div><table>${rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('')}</table></div>`)
        .addTo(ug ? G.ugline : ht ? G.htline : G.ltline)
    }
    for (const p of data.poles) {
      if (!vis(p.feeder_id)) continue
      const k = kindKey(p.kind)
      const info = { type: `${p.kind} pole`, title: p.nin || p.pole_no, rows: [['Pole number', p.pole_no], ['Type', p.pole_type], ['Condition', p.pole_condition],
        ['Voltage', p.voltage_level], ['Feeder', names.f[p.feeder_id]], ['DTC', p.dtc_id ? names.d[p.dtc_id] || `#${p.dtc_id}` : 'none (feeder line)'],
        ['Connections drawn', p.connected ? deg[p.asset_id] || 0 : 'no connection record (unknown)'], ['Latitude', p.lat], ['Longitude', p.lon]] }
      const mk = L.circleMarker([p.lat, p.lon], { renderer: G.rPts, radius: k === 'lt' ? 3.6 : 5, color: '#0b1220', weight: 1, fillColor: SYM[k], fillOpacity: 0.95 })
        .bindPopup(popupHtml(info))
      mk.on('click', () => select(`a:${p.asset_id}`, info, [p.lat, p.lon]))
      mk.addTo(G[k])
      idx.current.asset[p.asset_id] = { ll: [p.lat, p.lon], layer: mk, info, key: `a:${p.asset_id}` }
      if (!p.connected) L.circleMarker([p.lat, p.lon], { renderer: G.rPts, radius: 8, color: SYM.unk, weight: 2, fill: false, interactive: false }).addTo(G.unk)
    }
    if (pending.current) { applyFocus(pending.current); pending.current = null; fitted.current = data }
    else if (fitted.current !== data) { fitScope(); fitted.current = data }
  }, [data, offF, fcolor])

  // ---- layer visibility
  useEffect(() => {
    const m = map.current
    if (!m) return
    const pairs = { subs: ['subs'], htline: ['htline'], ltline: ['ltline'], ugline: ['ugline'], equip: ['equip'], ht: ['ht'], both: ['both'], lt: ['lt'], dtc: ['dtc'], unk: ['unk'] }
    for (const [k, gs] of Object.entries(pairs)) for (const g of gs) {
      const lg = groups.current[g]
      if (on[k] && !m.hasLayer(lg)) lg.addTo(m)
      if (!on[k] && m.hasLayer(lg)) m.removeLayer(lg)
    }
  }, [on])

  function fitScope(pred) {
    const m = map.current
    if (!m || !data) return
    const pts = data.poles.filter((p) => !pred || pred(p)).map((p) => [p.lat, p.lon])
      .concat(data.dtcs.filter((d) => d.lat != null && (!pred || pred({ ...d, dtc_id: d.id }))).map((d) => [d.lat, d.lon]))
    if (!pred && data.substation.has_location) pts.push([data.substation.lat, data.substation.lon])
    if (pts.length) m.fitBounds(L.latLngBounds(pts).pad(0.06), { maxZoom: 18 })
  }

  function applyFocus(f) {
    if (!f || !data) return
    if (f.asset_id && idx.current.asset[f.asset_id]) {
      const it = idx.current.asset[f.asset_id]
      return select(it.key, it.info, it.ll, it.layer, 18)
    }
    if (f.dtc_id) {
      const a = idx.current.dtc[f.dtc_id]
      fitScope((p) => p.dtc_id === f.dtc_id)
      const it = a && idx.current.asset[a]
      const d = hier && [...hier.feeders.flatMap((x) => x.dtcs), ...hier.dtcs_without_feeder].find((x) => x.id === f.dtc_id)
      if (it) return select(it.key, it.info, it.ll, it.layer)
      return setSel({ key: `dtc:${f.dtc_id}`, info: { type: 'DTC', title: d?.name || `DTC #${f.dtc_id}`, rows: [['Location', 'transformer asset has no coordinates — its LT poles are shown']] } })
    }
    if (f.feeder_id) {
      fitScope((p) => p.feeder_id === f.feeder_id)
      const h = hier?.feeders.find((x) => x.id === f.feeder_id)
      if (h) setSel({ key: `f:${h.id}`, info: { type: 'Feeder', title: h.name, rows: [['Code', h.code], ['HT poles', fmt(h.ht_poles)], ['HT poles feeding DTCs', h.ht_poles_feeding_dtcs],
        ['DTCs', h.dtc_count], ['DTCs linked to an HT pole', h.dtcs_linked_to_ht_pole], ['LT poles on DTCs', fmt(h.lt_poles_on_dtcs)], ['LT poles without DTC', h.lt_poles_without_dtc],
        ['Total poles', fmt(h.poles_total)], ['Location', 'feeders have no own coordinates; drawn as their recorded HT lines']] } })
      if (selRing.current) { map.current.removeLayer(selRing.current); selRing.current = null }
    }
  }
  const focus = (f) => applyFocus(f)

  // ---- search
  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return }
    const t = setTimeout(() => api.search(q.trim()).then((r) => setHits(r.results)).catch(() => setHits([])), 250)
    return () => clearTimeout(t)
  }, [q])
  const pick = (h) => {
    setHits([]); setQ('')
    if (!h.substation_id) {
      if (h.lat != null) select(`a:${h.id}`, { type: 'Pole', title: h.label, rows: [['Network', 'not linked to a substation'], ['Latitude', h.lat], ['Longitude', h.lon]] }, [h.lat, h.lon], null, 18)
      return
    }
    const f = h.type === 'pole' ? { asset_id: h.id } : h.type === 'dtc' ? { dtc_id: h.id } : h.type === 'feeder' ? { feeder_id: h.id } : {}
    if (h.substation_id === sid && data) applyFocus(f)
    else { pending.current = f; setSid(h.substation_id) }
  }

  const back = () => {
    setSid(null); setSel(null)
    if (selRing.current) { map.current.removeLayer(selRing.current); selRing.current = null }
    const pts = overview?.substations.filter((s) => s.has_network).map((s) => [s.lat, s.lon])
    if (pts?.length) map.current.fitBounds(L.latLngBounds(pts).pad(0.5), { maxZoom: 12 })
  }

  const st = data?.stats
  const tt = hier?.totals
  const counts = st ? { subs: overview?.substations.length, htline: data.lines.filter((l) => !l.underground && l.kind === 'HT').length, ltline: data.lines.filter((l) => !l.underground && l.kind !== 'HT').length,
    ugline: st.underground_drawn, equip: st.equipment_on_map,
    ht: st.by_kind.HT, both: st.by_kind['HT+LT'], lt: st.by_kind.LT + st.by_kind.UNSPECIFIED, dtc: st.dtcs - st.dtcs_without_coordinates, unk: st.orphan_poles } : { subs: overview?.substations.length }

  return (
    <div className="gis">
      <aside className="gis-side">
        <div className="gis-search">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search substation, feeder, DTC, pole NIN…" />
          {hits.length > 0 && (
            <div className="gis-hits">
              {hits.map((h) => (
                <div key={`${h.type}${h.id}`} className="hit" onClick={() => pick(h)}>
                  <span className={`ht-${h.type}`}>{h.type.toUpperCase()}</span><b>{h.label}</b><small>{h.sub}</small>
                </div>
              ))}
            </div>
          )}
        </div>
        {!sid && (
          <div className="gis-intro">
            <h4>Substations</h4>
            {overview ? <p><b>{fmt(overview.substations.length)}</b> of {fmt(overview.total)} substations have coordinates and are on the map
              ({fmt(overview.without_coordinates)} without). Large red markers have feeders / DTCs / poles recorded — click one, or search.</p> : <p className="muted">loading…</p>}
            {overview?.substations.filter((s) => s.has_network).map((s) => (
              <div key={s.id} className="tr" onClick={() => setSid(s.id)}><i className="tdot" style={{ background: SYM.sub }} /><span className="tl"><b>{s.name}</b></span></div>
            ))}
          </div>
        )}
        {sid && (
          <div className="gis-tree">
            <div className="gis-scope">
              <a onClick={back}>◂ All substations</a>
              <h3>{hier?.substation.name || data?.substation.name || '…'}</h3>
              {tt && <div className="gis-tot">
                <span><b>{tt.feeders}</b> feeders</span><span><b>{fmt(tt.ht_poles)}</b> HT poles</span><span><b>{fmt(tt.dtcs)}</b> DTCs</span>
                <span><b>{fmt(tt.lt_poles_on_dtcs)}</b> LT poles</span><span><b>{fmt(tt.poles_total)}</b> poles total</span>
              </div>}
              {st && <div className="muted small">{fmt(st.poles_on_map)} / {fmt(st.poles_total)} poles located · {fmt(st.connections_drawn)} recorded connections drawn
                {st.truncated ? ' · showing first ' + fmt(st.poles_on_map) : ''}</div>}
              <div className="gis-actions">
                <a className="btn sm" href={`/api/report?format=xlsx&include_poles=true&substation=${sid}`}>⬇ Excel (full hierarchy)</a>
                <a className="btn sm" href={`/api/report?format=pdf&substation=${sid}`}>⬇ PDF</a>
              </div>
            </div>
            {busy && <div className="muted pad">loading network…</div>}
            {hier && (
              <div className="tree">
                <div className="tr root"><i className="tdot" style={{ background: SYM.sub }} /><span className="tl" onClick={() => focus({ asset_id: data?.substation.asset_id })}>
                  <b>Substation</b> {hier.substation.name}</span></div>
                {hier.feeders.map((f) => (
                  <FeederNode key={f.id} f={f} color={fcolor[f.id]} visible={!offF[f.id]} setVisible={(v) => setOffF({ ...offF, [f.id]: !v })} focus={focus} selKey={sel?.key} />
                ))}
                {hier.dtcs_without_feeder.length > 0 && (
                  <Row depth={1} color={SYM.dtc} label={`DTCs without a feeder (${hier.dtcs_without_feeder.length})`} />
                )}
                <div className="muted small pad">{hier.notes.join(' ')}</div>
              </div>
            )}
          </div>
        )}
      </aside>

      <div className="gis-map">
        <div ref={el} className={`leaflet-host ${base === 'blank' || !base ? 'blank' : 'dark'}`} />
        <div className="gis-layers">
          <div className="gl-h">Layers & legend</div>
          {LAYERS.map(([k, lab, shape, col]) => (
            <label key={k} className="gl"><input type="checkbox" checked={on[k]} onChange={() => setOn({ ...on, [k]: !on[k] })} />
              <Swatch shape={shape} color={col} />{lab}{counts[k] != null && <small>{fmt(counts[k])}</small>}</label>
          ))}
          <div className="gl-h">Base map</div>
          <label className={`gl ${tst?.vector?.available ? '' : 'dis'}`}><input type="radio" disabled={!tst?.vector?.available} checked={base === 'vector'} onChange={() => setBase('vector')} />
            Streets (offline vector){tst?.vector?.available && <small>{tst.vector.size_mb} MB</small>}</label>
          {tst?.raster?.available && <label className="gl"><input type="radio" checked={base === 'raster'} onChange={() => setBase('raster')} />Raster tiles (local)</label>}
          <label className="gl"><input type="radio" checked={base === 'blank'} onChange={() => setBase('blank')} />Plain grid</label>
          {tst && !tst.vector.available && <div className="gl-note">No offline street map installed yet. Run <code>tools/download_offline_map.sh</code> once while online; the network itself is always drawn from the database.</div>}
          {base === 'raster' && tileMiss > 0 && <div className="gl-note">Some raster tiles are not available locally.</div>}
        </div>
        {sel && (
          <div className="gis-sel">
            <div className="gp-t">{sel.info.type}</div>
            <b>{sel.info.title}</b>
            <table><tbody>{sel.info.rows.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v ?? '–'}</td></tr>)}</tbody></table>
            <a onClick={() => setSel(null)}>close</a>
          </div>
        )}
        {err && <div className="d-msg err">{err}</div>}
        {cursor && <div className="gis-xy">{cursor[0].toFixed(6)}, {cursor[1].toFixed(6)}</div>}
      </div>
    </div>
  )
}
