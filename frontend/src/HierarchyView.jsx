import React, { useEffect, useState } from 'react'
import { api, fmt } from './api.js'

// Substation -> Feeder -> HT pole -> DTC -> LT pole, as tables (all figures from /api/hierarchy, live database)

function Pager({ page, size, total, onPage }) {
  const last = Math.max(1, Math.ceil(total / size))
  return (
    <div className="pager">
      <button className="btn sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>‹ Prev</button>
      <span className="muted">page {page} / {last} · {fmt(total)} rows</span>
      <button className="btn sm" disabled={page >= last} onClick={() => onPage(page + 1)}>Next ›</button>
    </div>
  )
}

function Table({ cols, rows, onRow, active }) {
  return (
    <div className="tbl"><div className="tbl-scroll tall">
      <table>
        <thead><tr>{cols.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={i} className={`${onRow ? 'click' : ''} ${active === i ? 'on' : ''}`} onClick={onRow ? () => onRow(i) : undefined}>
            {r.map((v, j) => <td key={j}>{typeof v === 'number' ? fmt(v) : v ?? '–'}</td>)}
          </tr>))}
        </tbody>
      </table>
    </div></div>
  )
}

function HtPoles({ feeder, onMap, subId }) {
  const [page, setPage] = useState(1)
  const [r, setR] = useState(null)
  useEffect(() => { setR(null); api.htPoles(feeder.id, page, 100).then(setR).catch(() => setR({ poles: [], total: 0 })) }, [feeder.id, page])
  if (!r) return <div className="muted pad">loading HT poles…</div>
  return (
    <>
      <Table cols={['NIN', 'Pole no', 'Kind', 'Type', 'Condition', 'Height (m)', 'Latitude', 'Longitude', 'Connections', 'Feeds DTC']}
        rows={r.poles.map((p) => [p.nin, p.pole_no, p.kind, p.pole_type, p.pole_condition, p.pole_height, p.latitude, p.longitude, p.connections,
          p.feeds_dtcs.map((d) => d.name).join(', ') || '–'])}
        onRow={(i) => onMap({ substation_id: subId, focus_asset_id: r.poles[i].asset_id, name: r.poles[i].nin })} />
      <Pager page={page} size={100} total={r.total} onPage={setPage} />
    </>
  )
}

function LtPoles({ dtc, onMap, subId }) {
  const [page, setPage] = useState(1)
  const [r, setR] = useState(null)
  useEffect(() => { setR(null); api.ltPoles(dtc.id, page, 100).then(setR).catch(() => setR({ poles: [], lt_total: 0, fed_by_ht_poles: [] })) }, [dtc.id, page])
  if (!r) return <div className="muted pad">loading LT poles…</div>
  return (
    <>
      <div className="muted pad small">Fed by HT pole: {r.fed_by_ht_poles.map((x) => x.nin).join(', ') || 'no recorded connection to an HT pole'}
        {r.dtc.lat != null ? ` · DTC location ${r.dtc.lat}, ${r.dtc.lon}` : ' · DTC location not recorded'}</div>
      <Table cols={['NIN', 'Pole no', 'Kind', 'Type', 'Condition', 'Height (m)', 'Latitude', 'Longitude', 'Connections']}
        rows={r.poles.map((p) => [p.nin, p.pole_no, p.kind, p.pole_type, p.pole_condition, p.pole_height, p.latitude, p.longitude, p.connections])}
        onRow={(i) => onMap({ substation_id: subId, focus_asset_id: r.poles[i].asset_id, name: r.poles[i].nin })} />
      <Pager page={page} size={100} total={r.lt_total} onPage={setPage} />
    </>
  )
}

export default function HierarchyView({ request, onMap }) {
  const [subs, setSubs] = useState([])
  const [sid, setSid] = useState(null)
  const [h, setH] = useState(null)
  const [fi, setFi] = useState(null)
  const [view, setView] = useState('dtc')
  const [di, setDi] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => { api.substations().then(setSubs).catch((e) => setErr(e.message)) }, [])
  useEffect(() => { if (request?.substation_id) setSid(request.substation_id) }, [request])
  useEffect(() => {
    if (!sid) return
    setH(null); setFi(null); setDi(null); setErr(null)
    api.hierarchy(sid).then(setH).catch((e) => setErr(e.message))
  }, [sid])

  const f = h && fi != null ? h.feeders[fi] : null
  const d = f && di != null ? f.dtcs[di] : null
  const t = h?.totals
  return (
    <div className="hier">
      <div className="d-bar">
        <div className="d-pick">
          <select value={sid || ''} onChange={(e) => setSid(Number(e.target.value) || null)}>
            <option value="">Select substation…</option>
            {subs.map((s) => <option key={s.id} value={s.id}>{s.name} — {s.feeders} feeders, {s.dtcs} DTCs</option>)}
          </select>
        </div>
        {sid && <div className="d-actions">
          <button className="btn sm" onClick={() => onMap({ substation_id: sid, name: h?.substation.name })}>🗺️ GIS map</button>
          <a className="btn sm" href={`/api/report?format=xlsx&include_poles=true&substation=${sid}`}>⬇ Excel (all levels)</a>
          <a className="btn sm" href={`/api/report?format=pdf&substation=${sid}`}>⬇ PDF</a>
        </div>}
      </div>
      {err && <div className="d-msg err">{err}</div>}
      {!sid && <div className="empty">Pick a substation to see Substation → Feeder → HT pole → DTC → LT pole, with counts at every level.</div>}
      {sid && !h && !err && <div className="empty">loading…</div>}
      {h && <>
        <div className="hcards">
          {[['Feeders', t.feeders], ['HT poles', t.ht_poles], ['HT poles feeding DTCs', t.ht_poles_feeding_dtcs], ['DTCs', t.dtcs], ['DTCs linked to an HT pole', t.dtcs_linked_to_ht_pole],
            ['LT poles on DTCs', t.lt_poles_on_dtcs], ['LT poles without DTC', t.lt_poles_without_dtc], ['Poles total', t.poles_total]].map(([k, v]) => (
            <div key={k} className="hcard"><b>{fmt(v)}</b><span>{k}</span></div>))}
        </div>
        <div className="panel"><div className="panel-head"><h3>Feeders of {h.substation.name}</h3><span className="muted small">click a feeder</span></div>
          <Table cols={['Feeder', 'Code', 'HT poles', 'HT poles feeding DTCs', 'DTCs', 'DTCs linked to HT pole', 'LT poles on DTCs', 'LT poles w/o DTC', 'Total poles']}
            rows={h.feeders.map((x) => [x.name, x.code, x.ht_poles, x.ht_poles_feeding_dtcs, x.dtc_count, x.dtcs_linked_to_ht_pole, x.lt_poles_on_dtcs, x.lt_poles_without_dtc, x.poles_total])}
            onRow={(i) => { setFi(i); setDi(null) }} active={fi} />
        </div>
        {f && <div className="panel">
          <div className="panel-head"><h3>Feeder {f.name}</h3>
            <div className="viewtabs"><button className={view === 'ht' ? 'on' : ''} onClick={() => setView('ht')}>HT poles ({fmt(f.ht_poles)})</button>
              <button className={view === 'dtc' ? 'on' : ''} onClick={() => setView('dtc')}>DTCs ({f.dtc_count})</button>
              <button onClick={() => onMap({ substation_id: sid, feeder_id: f.id, name: f.name })}>🗺️ on map</button></div></div>
          {view === 'ht' ? <HtPoles feeder={f} onMap={onMap} subId={sid} /> : (
            <Table cols={['DTC', 'Code', 'NIN', 'Fed by HT pole', 'LT poles', 'All poles', 'Orphan poles', 'Transformer asset']}
              rows={f.dtcs.map((x) => [x.name, x.code, x.nin, x.fed_by_ht_poles.map((p) => p.nin).join(', ') || 'not recorded', x.lt_poles, x.poles.total, x.orphan_poles, x.has_transformer_asset ? 'yes' : 'no'])}
              onRow={setDi} active={di} />)}
        </div>}
        {d && view === 'dtc' && <div className="panel">
          <div className="panel-head"><h3>LT poles of DTC {d.name} ({d.code})</h3>
            <button className="btn sm" onClick={() => onMap({ substation_id: sid, dtc_id: d.id, name: d.name })}>🗺️ on map</button></div>
          <LtPoles dtc={d} onMap={onMap} subId={sid} />
        </div>}
        <div className="muted small pad">{h.notes.join(' ')}</div>
      </>}
    </div>
  )
}
