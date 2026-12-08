import React, { useEffect, useMemo, useRef, useState } from 'react'
import { fmt } from './api.js'

const W = 1100, PAD = 50
const FEEDER_COLORS = ['#38bdf8', '#f472b6', '#a3e635', '#fbbf24', '#c084fc', '#2dd4bf', '#e2e8f0', '#60a5fa']
const KCOL = { HT: '#f97316', LT: '#10b981', 'HT+LT': '#14b8a6' }
const short = (t, n) => (t.length > n ? t.slice(0, n - 1) + '…' : t)

// Interactive digital network diagram from real coordinates + recorded connections (wheel = zoom, drag = pan).
export default function Schematic({ data, on = { ht: true, lt: true, both: true, dtc: true, lines: true } }) {
  const svg = useRef(null)
  const [t, setT] = useState({ x: 0, y: 0, k: 1 })
  const drag = useRef(null)

  const lay = useMemo(() => {
    const pts = [...data.poles.map((p) => [p.lat, p.lon]), ...data.dtcs.filter((d) => d.lat != null).map((d) => [d.lat, d.lon])]
    const s = data.substation
    if (s.has_location) pts.push([s.lat, s.lon])
    if (!pts.length) return null
    const lats = pts.map((p) => p[0]), lons = pts.map((p) => p[1])
    const la0 = Math.min(...lats), la1 = Math.max(...lats), lo0 = Math.min(...lons), lo1 = Math.max(...lons)
    const kx = Math.cos(((la0 + la1) / 2) * Math.PI / 180)
    const wM = Math.max((lo1 - lo0) * kx, 1e-6), hM = Math.max(la1 - la0, 1e-6)
    const H = Math.round(Math.min(Math.max(((W - 2 * PAD) * hM) / wM + 2 * PAD + 40, 460), 760))   // frame follows the network's shape
    const sc = Math.min((W - 2 * PAD) / wM, (H - 2 * PAD - 40) / hM)
    const ox = (W - wM * sc) / 2, oy = (H - hM * sc) / 2 + 20
    const xy = (la, lo) => [ox + (lo - lo0) * kx * sc, oy + (la1 - la) * sc]
    const pos = {}, feederOf = {}
    data.poles.forEach((p) => { pos[p.asset_id] = xy(p.lat, p.lon); feederOf[p.asset_id] = p.feeder_id })
    data.dtcs.forEach((d) => { if (d.lat != null) { pos[d.asset_id] = xy(d.lat, d.lon); feederOf[d.asset_id] = d.feeder_id } })
    if (s.has_location) pos[s.asset_id] = xy(s.lat, s.lon)
    // default view: the dense core (2nd-98th percentile of assets); far-away outliers stay reachable via "Show all"
    const ids = Object.keys(pos), xs = ids.map((i) => pos[i][0]).sort((a, b) => a - b), ys = ids.map((i) => pos[i][1]).sort((a, b) => a - b)
    const q = (a, f) => a[Math.min(a.length - 1, Math.max(0, Math.round(f * (a.length - 1))))]
    let x0 = q(xs, 0.02), x1 = q(xs, 0.98), y0 = q(ys, 0.02), y1 = q(ys, 0.98)
    if (s.has_location) { const [sx, sy] = pos[s.asset_id]; x0 = Math.min(x0, sx); x1 = Math.max(x1, sx); y0 = Math.min(y0, sy); y1 = Math.max(y1, sy) }
    const bw = Math.max(x1 - x0, 40) * 1.12, bh = Math.max(y1 - y0, 40) * 1.16
    const kf = Math.min((W - 80) / bw, (H - 130) / bh, 60)
    const core = kf > 1.08 ? { k: kf, x: W / 2 - ((x0 + x1) / 2) * kf, y: (H + 40) / 2 - ((y0 + y1) / 2) * kf } : { x: 0, y: 0, k: 1 }
    return { H, pos, feederOf, mPerUnit: 111320 / sc, core }
  }, [data])

  useEffect(() => setT(lay ? lay.core : { x: 0, y: 0, k: 1 }), [lay])
  // non-passive wheel so the page does not scroll while zooming
  useEffect(() => {
    const el = svg.current
    if (!el) return
    const onWheel = (e) => {
      e.preventDefault()
      const r = el.getBoundingClientRect()
      const px = ((e.clientX - r.left) / r.width) * W, py = ((e.clientY - r.top) / r.height) * (lay?.H || 1)
      setT((o) => { const k = Math.min(60, Math.max(1, o.k * (e.deltaY < 0 ? 1.25 : 0.8))); return { k, x: px - ((px - o.x) / o.k) * k, y: py - ((py - o.y) / o.k) * k } })
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [lay])

  const feederIdx = useMemo(() => Object.fromEntries(data.feeders.map((f, i) => [f.id, i])), [data])
  const col = (fid) => FEEDER_COLORS[(feederIdx[fid] ?? 0) % FEEDER_COLORS.length]
  const k = t.k

  // DTC labels: greedy de-collision in screen space, so zooming in reveals more names
  const labelled = useMemo(() => {
    if (!lay) return new Set()
    const placed = [], out = new Set(), s = data.substation
    if (s.has_location) { const [x, y] = lay.pos[s.asset_id]; placed.push([x * k + t.x, y * k + t.y, 170]) }
    for (const d of data.dtcs) {
      if (d.lat == null) continue
      const [x, y] = lay.pos[d.asset_id]
      const sx = x * k + t.x, sy = y * k + t.y, w = Math.min(d.name.length, 22) * 6.3 + 14
      if (sx < -20 || sx > W + 20 || sy < -20 || sy > lay.H + 20) continue
      if (!placed.some(([px, py, pw]) => Math.abs(py - sy) < 14 && sx < px + pw && px < sx + w)) { placed.push([sx, sy, w]); out.add(d.id) }
    }
    return out
  }, [lay, data, k, t.x, t.y])

  if (!lay) return <div className="muted">No located assets to draw.</div>
  const { H, pos, feederOf } = lay
  const s = data.substation
  const title = data.scope === 'dtc' ? 'DTC' : data.scope === 'feeder' ? 'Feeder' : 'Substation'
  const barM = [5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000].find((v) => (v / lay.mPerUnit) * k >= 80) || 10000

  const toSvg = (e) => { const r = svg.current.getBoundingClientRect(); return [((e.clientX - r.left) / r.width) * W, ((e.clientY - r.top) / r.height) * H] }
  const zoomBy = (f) => setT((o) => { const kk = Math.min(60, Math.max(1, o.k * f)), cx = W / 2, cy = H / 2; return { k: kk, x: cx - ((cx - o.x) / o.k) * kk, y: cy - ((cy - o.y) / o.k) * kk } })
  const onDown = (e) => { drag.current = { p: toSvg(e), t }; svg.current.setPointerCapture(e.pointerId) }
  const onMove = (e) => {
    if (!drag.current) return
    const [px, py] = toSvg(e), d = drag.current
    setT({ k: d.t.k, x: d.t.x + px - d.p[0], y: d.t.y + py - d.p[1] })
  }
  const onUp = () => { drag.current = null }

  function download(kind) {
    const xml = new XMLSerializer().serializeToString(svg.current)
    const save = (b, f) => { const a = document.createElement('a'); a.href = URL.createObjectURL(b); a.download = f; a.click() }
    if (kind === 'svg') return save(new Blob([xml], { type: 'image/svg+xml' }), 'network-diagram.svg')
    const img = new Image()
    img.onload = () => {
      const c = document.createElement('canvas'); c.width = W * 2; c.height = H * 2
      const g = c.getContext('2d'); g.scale(2, 2); g.drawImage(img, 0, 0)
      c.toBlob((b) => save(b, 'network-diagram.png'))
    }
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(xml)
  }

  const legendRows = 5 + data.feeders.length + 1
  return (
    <div className="schem">
      <svg ref={svg} xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${W} ${H}`} width="100%" style={{ background: '#08131f', borderRadius: 10, display: 'block', cursor: drag.current ? 'grabbing' : 'grab', touchAction: 'none' }}
        onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onPointerLeave={onUp} onDoubleClick={() => setT(lay.core)}>
        <defs>
          <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#12263a" strokeWidth="1" /></pattern>
          <clipPath id="frame"><rect width={W} height={H} rx="10" /></clipPath>
        </defs>
        <rect width={W} height={H} fill="url(#grid)" />
        <g clipPath="url(#frame)"><g transform={`translate(${t.x} ${t.y}) scale(${k})`}>
          {on.lines && <g strokeLinecap="round">
            {data.lines.map((l) => {
              const a = pos[l.from], b = pos[l.to]
              return a && b ? <line key={l.id} x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={col(feederOf[l.from] ?? feederOf[l.to])} strokeWidth={2 / k} opacity="0.85" /> : null
            })}
          </g>}
          {data.poles.filter((p) => on[p.kind === 'HT' ? 'ht' : p.kind === 'HT+LT' ? 'both' : 'lt']).map((p) => {
            const [x, y] = pos[p.asset_id]
            const r = (p.kind === 'HT' ? 4.6 : 3.4) / Math.sqrt(k)
            return <g key={p.asset_id}><title>{`${p.kind} pole ${p.pole_no || p.nin}${p.connected ? '' : ' — connection unknown'}`}</title>
              {!p.connected && <circle cx={x} cy={y} r={r * 2.1} fill="none" stroke="#ff4d4d" strokeWidth={1.3 / k} strokeDasharray={`${2 / k} ${2 / k}`} />}
              <circle cx={x} cy={y} r={r} fill={KCOL[p.kind] || '#10b981'} stroke="#08131f" strokeWidth={1 / k} /></g>
          })}
          {on.dtc && data.dtcs.filter((d) => d.lat != null).map((d) => {
            const [x, y] = pos[d.asset_id], z = 7.5 / Math.sqrt(k)
            return <g key={d.id}><title>{`DTC ${d.name} (${d.code})`}</title>
              <rect x={x - z} y={y - z} width={2 * z} height={2 * z} transform={`rotate(45 ${x} ${y})`} fill="#8b5cf6" stroke="#e9d5ff" strokeWidth={1.5 / k} />
              {labelled.has(d.id) && <text x={x + 11 / k} y={y - 9 / k} fill="#e9d5ff" fontSize={11 / k} fontFamily="sans-serif" stroke="#08131f" strokeWidth={3 / k} paintOrder="stroke">{short(d.name, 22)}</text>}</g>
          })}
          {s.has_location && (() => { const [x, y] = pos[s.asset_id], z = 13 / Math.sqrt(k); return <g><title>{`Substation ${s.name}`}</title>
            <rect x={x - z} y={y - z} width={2 * z} height={2 * z} rx={5 / k} fill="#ef4444" stroke="#fff" strokeWidth={2 / k} />
            <text x={x} y={y + z * 0.42} textAnchor="middle" fontSize={z * 1.2} fill="#fff">⚡</text>
            <text x={x + z + 5 / k} y={y + 4 / k} fill="#fecaca" fontSize={12.5 / k} fontWeight="700" fontFamily="sans-serif" stroke="#08131f" strokeWidth={3 / k} paintOrder="stroke">{s.name}</text></g> })()}
        </g></g>
        {/* fixed overlay: title, north arrow, scale bar, legend */}
        <rect x="0" y="0" width={W} height="54" fill="#08131f" opacity="0.88" clipPath="url(#frame)" />
        <text x="18" y="26" fill="#e6f1ff" fontSize="17" fontWeight="700" fontFamily="sans-serif">{short(s.name, 48)} — {title.toLowerCase()} network diagram</text>
        <text x="18" y="44" fill="#7f9bb8" fontSize="11.5" fontFamily="sans-serif">Real asset coordinates · lines only where a connection record exists · scroll to zoom, drag to pan, double-click to reset</text>
        <g transform={`translate(${W - 34},${H - 56})`} fill="#9fb6cf" fontFamily="sans-serif" fontSize="11" textAnchor="middle"><path d="M0 -16 L7 6 L0 1 L-7 6Z" /><text y="21">N</text></g>
        <g transform={`translate(18,${H - 20})`} fill="#9fb6cf" fontFamily="sans-serif" fontSize="11"><rect width={(barM / lay.mPerUnit) * k} height="4" fill="#9fb6cf" /><text y="-6">{barM >= 1000 ? barM / 1000 + ' km' : barM + ' m'}</text></g>
        <g transform={`translate(${W - 236},${H - 14 - legendRows * 17})`} fontFamily="sans-serif" fontSize="11" fill="#cbd5e1">
          <rect x="-10" y="-14" width="228" height={legendRows * 17 + 12} rx="8" fill="#0b1b2b" stroke="#1f3a56" opacity="0.95" />
          {[['Substation', '#ef4444'], ['DTC', '#8b5cf6'], ['HT pole', KCOL.HT], ['LT pole', KCOL.LT], ['HT+LT pole', KCOL['HT+LT']]].map(([n, c], i) =>
            <g key={n} transform={`translate(0,${i * 17})`}><circle cx="5" cy="-3" r="5" fill={c} /><text x="18">{n}</text></g>)}
          {data.feeders.map((f, i) => <g key={f.id} transform={`translate(0,${(5 + i) * 17})`}><rect y="-5" width="12" height="3" fill={col(f.id)} /><text x="18">{short(f.name, 30)}</text></g>)}
          <g transform={`translate(0,${(5 + data.feeders.length) * 17})`}><circle cx="5" cy="-3" r="5" fill="none" stroke="#ff4d4d" strokeDasharray="2 2" /><text x="18">connection unknown</text></g>
        </g>
      </svg>
      <div className="schem-bar">
        <span className="muted">{fmt(data.stats.poles_on_map)} poles · {fmt(data.stats.dtcs)} DTCs · {fmt(data.stats.connections_drawn)} recorded connections · zoom ×{k.toFixed(1)}</span>
        <span>
          <button className="btn sm" onClick={() => zoomBy(1.5)}>＋</button> <button className="btn sm" onClick={() => zoomBy(1 / 1.5)}>－</button> <button className="btn sm" onClick={() => setT(lay.core)}>Fit</button> <button className="btn sm" onClick={() => setT({ x: 0, y: 0, k: 1 })}>Show all</button>{' '}
          <button className="btn sm" onClick={() => download('png')}>⬇ PNG</button> <button className="btn sm" onClick={() => download('svg')}>⬇ SVG</button>
        </span>
      </div>
    </div>
  )
}
