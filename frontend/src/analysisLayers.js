// Draws analysis results (connectivity, validation, GIS checks) as toggleable Leaflet layers with distinct symbols.
// Every layer entry says whether it is a database fact or a GIS-derived potential risk.
import L from 'leaflet'

const esc = (s) => String(s ?? '–').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
const ok = (p) => Array.isArray(p) && p[0] != null && p[1] != null
const ll = (x) => (x && x.lat != null ? [x.lat, x.lon] : null)

export const ANALYSES = [
  ['connectivity', 'Connectivity: cut points, endpoints, breaks'],
  ['validation', 'Attribute validation issues'],
  ['trees', 'Tree / vegetation encroachment'],
  ['proximity', 'Buildings & road proximity'],
  ['anomalies', 'Span / GPS anomalies & suggestions'],
]

function layer(key, label, color, shape, basis) {
  return { key, label, color, shape, basis, count: 0, group: L.layerGroup(), items: [] }
}

let HIDE = null      // (item, points) => true when the item belongs to a feeder that is switched off

// Highlights: a dark halo under a bright, filled symbol, so they stand out on both light and dark base maps
// and over the (faded) network.
function pt(lay, p, opts, tip, item, onPick) {
  if (!ok(p) || (HIDE && HIDE(item, [p]))) return
  const o = { radius: 7, weight: 3, fill: true, fillOpacity: 0.45, ...opts }
  if (o.fill && o.fillColor == null) o.fillColor = o.color
  L.circleMarker(p, { renderer: o.renderer, radius: o.radius + 2, color: '#0b1220', weight: o.weight + 3, opacity: 0.75, fill: false, interactive: false }).addTo(lay.group)
  const m = L.circleMarker(p, o).bindTooltip(tip, { direction: 'top', offset: [0, -6] })
  if (item?.asset_id && onPick) m.on('click', () => onPick(item))
  m.addTo(lay.group)
  lay.count += 1
  lay.items.push({ ...item, tip, ll: p })
}

function seg(lay, a, b, opts, tip, item, onPick) {
  if (!ok(a) || !ok(b) || (HIDE && HIDE(item, [a, b]))) return
  const o = { weight: 5, opacity: 0.95, ...opts }
  L.polyline([a, b], { renderer: o.renderer, color: '#0b1220', weight: o.weight + 4, opacity: 0.7, interactive: false }).addTo(lay.group)
  const l = L.polyline([a, b], o).bindTooltip(tip, { sticky: true })
  if (onPick && item?.asset_id) l.on('click', () => onPick(item))
  l.addTo(lay.group)
  lay.count += 1
  lay.items.push({ ...item, tip, ll: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] })
}

export function buildLayers(type, data, renderer, onPick, hide = null) {
  HIDE = hide
  try { return build(type, data, renderer, onPick) } finally { HIDE = null }
}

function build(type, data, renderer, onPick) {
  const R = { renderer }
  const out = []
  if (type === 'connectivity') {
    const cut = layer('cut', 'Cut points (2+ outgoing; large ≥ 10 downstream)', '#ef4444', 'c', 'database connections')
    for (const c of data.cut_points) {
      const crit = c.affected >= 10
      pt(cut, ll(c), { ...R, radius: crit ? Math.min(6 + Math.log2(c.affected), 14) : 6, weight: 2.5, color: crit ? '#ff1744' : '#ff8a80', fillOpacity: crit ? 0.55 : 0.4 },
        `<b>Cut point</b> ${esc(c.label)}<br>${c.outgoing} outgoing connections · ${c.affected} assets downstream`, c, onPick)
    }
    const br = layer('bridge', 'Bridge connections (only path)', '#f87171', 'dash', 'database connections')
    for (const b of data.bridges.filter((x) => x.affected >= 10)) seg(br, b.a, b.b, { ...R, color: '#f87171', dashArray: '6 5', weight: 4 }, `<b>Bridge</b> ${esc(b.from_label)} → ${esc(b.to_label)}<br>${b.affected} assets beyond it`, { asset_id: b.to, pair: [b.from, b.to] }, onPick)
    const end = layer('end', 'Endpoints (line tail ends)', '#f8fafc', 'sq', 'database connections')
    for (const e of data.endpoints) pt(end, ll(e), { ...R, radius: 4, color: '#0b1220', weight: 1, fill: true, fillColor: '#f8fafc', fillOpacity: 1 }, `<b>Endpoint</b> ${esc(e.label)}`, e, onPick)
    const jn = layer('junc', 'Junctions (3+ connections)', '#22d3ee', 'c', 'database connections')
    for (const e of data.junctions) pt(jn, ll(e), { ...R, radius: 5, color: '#22d3ee', weight: 2 }, `<b>Junction</b> ${esc(e.label)} — ${e.degree} connections`, e, onPick)
    const iso = layer('iso', 'Disconnected (no connection record)', '#e879f9', 'ring', 'database')
    for (const e of data.isolated) pt(iso, ll(e), { ...R, radius: 8, color: '#e879f9', weight: 2.5 }, `<b>Disconnected</b> ${esc(e.label)}`, e, onPick)
    const brk = layer('break', 'Sections with no recorded source', '#fb7185', 'ring', 'database connections')
    for (const c of data.components.filter((x) => !x.has_source)) {
      for (const s of c.sample) pt(brk, ll(s), { ...R, radius: 10, color: '#fb7185', weight: 3, dashArray: '3 3' }, `<b>Network break</b> section ${c.index + 1}: ${c.size} assets, no source recorded`, s, onPick)
    }
    const dup = layer('dup', 'Duplicate connection records', '#fb923c', 'ln', 'database')
    for (const d of data.duplicates) seg(dup, d.a, d.b, { ...R, color: '#fb923c', weight: 7, opacity: 0.8 }, `<b>${d.records} records</b> ${esc(d.a_label)} — ${esc(d.b_label)}<br>ids ${d.connection_ids.join(', ')}`, { asset_id: d.pair[0], pair: d.pair }, onPick)
    const cx = layer('cross', 'Wired to another feeder', '#a78bfa', 'ring', 'database')
    for (const c of data.cross_feeder) pt(cx, ll(c), { ...R, radius: 9, color: '#a78bfa', weight: 3 }, `<b>Cross-feeder</b> ${esc(c.label)}<br>own: ${esc(c.own_feeder_name)}; also: ${esc(c.other_feeder_names.join(', '))}`, c, onPick)
    const nout = layer('noout', 'Poles with no outgoing connection', '#ffd600', 'c', 'database connections')
    for (const e of data.no_outgoing || []) pt(nout, ll(e), { ...R, radius: 7, color: '#ffd600', fillOpacity: 0.8 }, `<b>No outgoing connection</b> ${esc(e.label)}<br>${e.incoming} incoming`, e, onPick)
    const nin = layer('noin', 'Assets with no incoming connection', '#00b0ff', 'c', 'database connections')
    for (const e of data.no_incoming || []) pt(nin, ll(e), { ...R, radius: 7, color: '#00b0ff', fillOpacity: 0.8 }, `<b>No incoming connection</b> ${esc(e.label)}<br>${e.outgoing} outgoing`, e, onPick)
    out.push(cut, br, end, jn, iso, brk, dup, cx, nout, nin)
  } else if (type === 'validation') {
    const sev = { 3: layer('v3', 'High-severity issues', '#ef4444', 'ring', 'database'), 2: layer('v2', 'Medium-severity issues', '#f59e0b', 'ring', 'database'), 1: layer('v1', 'Minor issues', '#facc15', 'ring', 'database') }
    for (const c of [...data.pole_checks, ...data.dtc_checks]) {
      for (const a of c.assets || []) pt(sev[c.severity] || sev[1], ll(a), { ...R, radius: 7 + c.severity, color: sev[c.severity]?.color || '#facc15', weight: 2.5 }, `<b>${esc(c.label)}</b><br>${esc(a.label || a.nin)}${a.detail ? '<br>' + esc(a.detail) : ''}`, a, onPick)
    }
    out.push(sev[3], sev[2], sev[1])
  } else if (type === 'trees') {
    const db = layer('tree_db', 'Poles with tree encroachment (survey)', '#00e676', 'c', 'database')
    for (const p of data.survey_flagged_poles.poles) pt(db, ll(p), { ...R, radius: 8, color: '#ffffff', fillColor: '#00e676', weight: 2.5, fillOpacity: 0.95 }, `<b>Survey: tree encroachment</b><br>${esc(p.nin)}${p.nearby_tree_height ? `<br>tree height ${p.nearby_tree_height} m` : ''}`, p, onPick)
    const veg = layer('veg', 'Spans through wooded / green areas', '#c6ff00', 'ln', 'gis')
    for (const s of data.spans_through_vegetation.items) seg(veg, s.a, s.b, { ...R, color: '#c6ff00', weight: 6 }, `<b>Potential:</b> ${esc(s.class)} span through ${esc(s.area || 'vegetation')} (${s.length_inside_m} m inside)`, null, onPick)
    const tl = layer('tree_line', 'Trees within safety distance of a line', '#ff9100', 'c', 'gis')
    for (const t of data.trees_near_lines.items) pt(tl, t.tree, { ...R, radius: 5, color: t.danger === 'high' ? '#ff1744' : '#ff9100', fillOpacity: 0.85 }, `<b>Tree</b> ${t.clearance_m} m from ${esc(t.class)} line (limit ${t.threshold_m} m)`, t, onPick)
    out.push(db, veg, tl)
  } else if (type === 'proximity') {
    const bl = layer('bld', 'Spans close to buildings', '#fbbf24', 'ln', 'gis')
    for (const s of data.lines_near_buildings?.items || []) seg(bl, s.a, s.b, { ...R, color: '#fbbf24', weight: 5 }, `<b>Potential:</b> span ${s.distance_m} m from a building`, null, onPick)
    const ru = layer('road_u', 'HT road crossings, no guarding recorded', '#ef4444', 'ln', 'gis + database')
    const rg = layer('road_g', 'HT road crossings with guarding', '#facc15', 'ln', 'gis + database')
    for (const s of data.ht_road_crossings?.items || []) seg(s.guarding_recorded ? rg : ru, s.a, s.b, { ...R, color: s.guarding_recorded ? '#facc15' : '#ef4444', weight: 5 }, `<b>HT span crosses</b> ${esc(s.road)}${s.guarding_recorded ? '' : '<br>no guarding recorded on either pole'}`, null, onPick)
    const pr = layer('onroad', 'Poles on a road centre line', '#f97316', 'ring', 'gis')
    for (const p of data.poles_on_road?.items || []) pt(pr, ll(p), { ...R, radius: 8, color: '#f97316', weight: 3 }, `<b>Pole ${p.distance_m} m from</b> ${esc(p.road)}`, p, onPick)
    out.push(bl, ru, rg, pr)
  } else if (type === 'anomalies') {
    const lg = layer('long', 'Unusually long spans', '#d946ef', 'ln', 'gis')
    for (const s of data.long_spans.items) seg(lg, s.a, s.b, { ...R, color: '#d946ef', weight: 5 }, `<b>Long span</b> ${s.length_m} m (max ${s.max_m})`, null, onPick)
    const sh = layer('short', 'Very short spans', '#f472b6', 'ring', 'gis')
    for (const s of data.short_spans.items) pt(sh, s.a, { ...R, radius: 7, color: '#f472b6', weight: 2.5 }, `<b>Short span</b> ${s.length_m} m: ${esc(s.from)} → ${esc(s.to)}`, null, onPick)
    const far = layer('far', 'LT poles far from their DTC', '#fb923c', 'ring', 'gis')
    for (const p of data.dtc_far_poles.items) pt(far, ll(p), { ...R, radius: 8, color: '#fb923c', weight: 3 }, `<b>${p.distance_m} m from its DTC</b> ${esc(p.label)}`, p, onPick)
    const su = layer('susp', 'Suspicious GPS positions', '#ef4444', 'ring', 'gis')
    for (const p of data.suspicious_gps.items) pt(su, ll(p), { ...R, radius: 10, color: '#ef4444', weight: 3, dashArray: '2 3' }, `<b>Suspicious GPS</b> ${esc(p.label)}<br>${esc(p.reasons.join('; '))}`, p, onPick)
    const sg = layer('sugg', 'GPS correction suggestions', '#34d399', 'dash', 'gis')
    for (const s of data.gps_suggestions.items) {
      if (ok(ll(s)) && ok(s.suggested) && !(HIDE && HIDE(s, [ll(s)]))) {
        L.polyline([ll(s), s.suggested], { ...R, color: '#34d399', weight: 2, dashArray: '4 4' }).addTo(sg.group)
      }
      pt(sg, s.suggested, { ...R, radius: 5, color: '#34d399', fill: true, fillOpacity: 0.9 }, `<b>Suggested position</b> for ${esc(s.label)}<br>${esc(s.method)}${s.moves_m != null ? ` — moves ${s.moves_m} m` : ''}`, { ...s, suggestion: true }, onPick)
    }
    const ov = layer('ovl', 'Overlapping poles (< 1 m apart)', '#fdba74', 'ring', 'gis')
    for (const o of data.overlapping.items) pt(ov, ll(o.a), { ...R, radius: 6, color: '#fdba74', weight: 2 }, `<b>${o.distance_m} m apart</b><br>${esc(o.a.label)}<br>${esc(o.b.label)}`, { ...o.a, pair: [o.a.asset_id, o.b.asset_id] }, onPick)
    out.push(lg, sh, far, su, sg, ov)
  }
  return out
}

export function summaryOf(type, data) {
  if (!data) return null
  if (type === 'connectivity') {
    const s = data.summary
    return `${s.assets} assets · ${s.components} section(s) · ${s.cut_points} cut points (${s.critical_cut_points} with ≥ 10 downstream) · ${s.isolated_assets} disconnected · ${s.duplicate_connections} duplicates`
  }
  if (type === 'validation') return `data-quality score ${data.score}/100 · ${data.poles} poles · ${data.dtcs} DTCs`
  if (type === 'trees') return `${data.survey_flagged_poles.count} poles flagged by survey (database) · ${data.spans_through_vegetation.count} spans through vegetation (GIS)` + (data.tree_inventory.loaded ? ` · ${data.trees_near_lines.count} trees near lines` : ' · no tree inventory loaded')
  if (type === 'proximity') return data.ht_road_crossings ? `${data.lines_near_buildings?.count ?? '–'} spans near buildings · ${data.ht_road_crossings.count} HT road crossings (${data.ht_road_crossings.unguarded} unguarded) · ${data.poles_on_road.count} poles on roads` : 'no building / road layer imported'
  return `${data.long_spans.count} long spans · ${data.suspicious_gps.count} suspicious GPS · ${data.gps_suggestions.count} suggestions · ${data.overlapping.count} overlaps`
}
