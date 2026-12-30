import React, { useEffect, useState } from 'react'
import { api, fmt, qstr } from './api.js'

const PAGE = 50
const show = (v) => (v === null || v === undefined || v === '' ? '–' : String(v))
const LEVELS = [['region', 'Region'], ['zone', 'Zone'], ['circle', 'Circle'], ['division', 'Division'], ['sub_division', 'Subdivision'],
  ['bu', 'BU'], ['substation', 'Substation'], ['feeder', 'Feeder']]

function Pick({ label, value, onChange, items }) {
  return <select className="inp" style={{ flex: '1 1 170px', width: 'auto' }} aria-label={label} value={value || ''} onChange={(e) => onChange(e.target.value)}>
    <option value="">{label}: all</option>
    {items.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
  </select>
}

function Table({ head, rows, onRow }) {
  return <div className="tbl"><div className="tbl-scroll tall"><table>
    <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i} className={onRow ? 'click' : ''} onClick={onRow && (() => onRow(i))}>
      {r.map((v, j) => <td key={j} title={show(v)}>{typeof v === 'number' && j > 1 ? fmt(v) : show(v).slice(0, 80)}</td>)}</tr>)}</tbody>
  </table></div></div>
}

export default function DataQuality({ active }) {
  const [opts, setOpts] = useState(null)
  const [f, setF] = useState({})
  const [data, setData] = useState(null)
  const [rule, setRule] = useState(null)
  const [page, setPage] = useState(1)
  const [recs, setRecs] = useState(null)
  const [detail, setDetail] = useState(null)
  const [extra, setExtra] = useState(null)        // {title, head, rows}
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)
  const set = (k, v) => { setF((o) => ({ ...o, [k]: v, ...(k === 'table' ? { column: '' } : {}) })); setRule(null); setDetail(null); setExtra(null) }
  const place = Object.fromEntries(LEVELS.map(([k]) => [k, f[k]]))

  useEffect(() => {
    if (active && !opts) api.dqOptions().then(setOpts).catch((e) => setErr(e.message))
  }, [active, version])
  useEffect(() => {
    if (!active) return
    let stale = false
    setBusy(true); setErr(null)
    api.dqSummary(f).then((d) => { if (!stale) setData(d) }).catch((e) => { if (!stale) setErr(e.message) }).finally(() => { if (!stale) setBusy(false) })
    return () => { stale = true }
  }, [active, f, version])
  useEffect(() => {
    if (!rule) { setRecs(null); return }
    let stale = false
    setRecs(null)
    api.dqRecords({ rule_id: rule.id, ...place, page, page_size: PAGE }).then((d) => { if (!stale) setRecs(d) }).catch((e) => setErr(e.message))
    return () => { stale = true }
  }, [rule, page])

  const run = (promise, then) => { setErr(null); promise.then(then).catch((e) => setErr(e.message)) }
  const attributes = () => run(api.dqAttributes({ table: f.table, ...place }), (rows) => setExtra({
    title: `Attributes of ${f.table}`,
    head: ['Column', 'Excel attribute', 'Type', 'Mandatory', 'Allowed values', 'Related', 'Missing', 'Invalid', 'Status'],
    rows: rows.map((r) => [r.column, r.attribute, r.type, r.mandatory === null ? null : r.mandatory ? 'Yes' : 'No', r.allowed.join(' / '), r.related, r.missing, r.invalid, r.status]),
  }))
  const gap = () => run(api.dqGap(), (g) => setExtra({
    title: ['Excel and database differences', ...g.conflicts].join(' · '),
    head: ['Gap', 'Table', 'Attribute / column'],
    rows: [...g.missing_in_database.map((x) => ['In Excel, not in database', x.table, x.attribute]),
      ...g.unmapped_sheets.map((x) => ['Excel sheet with no table', null, x.sheet]),
      ...g.undocumented_columns.map((x) => ['In database, not in Excel', x.table, x.column])],
  }))
  const upload = (file) => file && run(api.dqUpload(file), () => { setOpts(null); setF({}); setRule(null); setExtra(null); setVersion((v) => v + 1) })

  const t = data?.totals
  return (
    <div>
      <div className="panel"><div className="pad ap-row" style={{ flexWrap: 'wrap' }}>
        {opts && <>
          {LEVELS.map(([k, label]) => <Pick key={k} label={label} value={f[k]} onChange={(v) => set(k, v)}
            items={k === 'bu' ? opts.bu.map((b) => [b, b]) : opts[k].map((o) => [o.id, o.name])} />)}
          <Pick label="Table" value={f.table} onChange={(v) => set('table', v)} items={Object.keys(opts.table).map((n) => [n, n])} />
          <Pick label="Attribute" value={f.column} onChange={(v) => set('column', v)} items={(opts.table[f.table] || []).map((c) => [c, c])} />
          <Pick label="Error category" value={f.category} onChange={(v) => set('category', v)} items={Object.entries(opts.category)} />
          <Pick label="Severity" value={f.severity} onChange={(v) => set('severity', v)} items={opts.severity.map((s) => [s, s])} />
        </>}
        <button className="btn sm" disabled={!f.table} onClick={attributes}>Attribute report</button>
        <button className="btn sm" onClick={gap}>Excel vs database</button>
        <label className="btn sm">Upload data model<input type="file" accept=".xlsx" hidden onChange={(e) => { upload(e.target.files[0]); e.target.value = '' }} /></label>
      </div></div>
      {err && <div className="pv-err">{err}</div>}
      {busy && <div className="pad muted" role="status">Running validation… the first run takes about half a minute.</div>}
      {t && <>
        <div className="cards">
          {[[t.records, 'Records checked'], [t.tables, 'Tables'], [t.attributes, 'Attributes'], [t.clean_records, 'Records with no confirmed error'],
            [t.quality === null ? '–' : `${t.quality}%`, 'Data quality (checks passed)'], [t.missing, 'Missing mandatory values'],
            [t.incorrect, 'Incorrect values'], [t.duplicates, 'Duplicate records'], [t.reference_errors, 'Reference & hierarchy errors'],
            [t.suspicious, 'To review']].map(([n, label]) =>
            <div className="card" key={label}><div className="num">{typeof n === 'number' ? fmt(n) : n}</div><div className="lbl">{label}</div></div>)}
        </div>
        {data.skipped_tables.length > 0 && <div className="pad muted">Not linked to the selected hierarchy level, so not counted: {data.skipped_tables.join(', ')}</div>}
      </>}
      {extra && <div className="panel">
        <div className="panel-head"><h3>{extra.title}</h3><button className="btn sm" onClick={() => setExtra(null)}>Close</button></div>
        <div className="pad"><Table head={extra.head} rows={extra.rows} /></div>
      </div>}
      {data && <div className="panel">
        <div className="panel-head"><h3>Checks that found problems</h3><span className="muted">{data.findings.length} · click a row to see its records</span></div>
        <div className="pad"><Table head={['Table', 'Attribute', 'Records', 'Severity', 'Error type', 'Expected / rule', 'Status']}
          rows={data.findings.map((x) => [x.table, x.column, fmt(x.count), x.severity, x.label, x.expected, x.confirmed ? 'Confirmed' : 'Review'])}
          onRow={(i) => { setRule(data.findings[i]); setPage(1); setDetail(null) }} /></div>
      </div>}
      {rule && <div className="panel">
        <div className="panel-head"><h3>{rule.table}.{rule.column} · {rule.label}</h3>
          <a className="btn sm" href={`/api/dq/export${qstr({ rule_id: rule.id, ...place })}`}>Export CSV</a></div>
        <div className="pad"><p className="muted">{rule.reason} Rule from: {rule.source}.</p>
          {!recs ? <div className="muted">Loading…</div> : <>
            <Table head={['Table', 'Attribute', 'Record ID', 'Record', 'Existing value', 'Expected / rule', 'Error type', 'Severity', 'Substation', 'Feeder', 'Suggestion']}
              rows={recs.rows.map((r) => [r.table, r.attribute, String(r.record_id), r.record, r.value, r.expected, r.error_type, r.severity, r.substation, r.feeder, r.suggestion])}
              onRow={(i) => run(api.dqRecord(recs.rows[i].table, recs.rows[i].record_id), setDetail)} />
            <div className="ap-row">
              <button className="btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <span className="muted">Page {page} of {Math.max(1, Math.ceil(recs.total / PAGE))} · {fmt(recs.total)} records</span>
              <button className="btn sm" disabled={page * PAGE >= recs.total} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          </>}
        </div>
      </div>}
      {detail && <div className="panel">
        <div className="panel-head"><h3>{detail.table} record {detail.id}</h3><button className="btn sm" onClick={() => setDetail(null)}>Close</button></div>
        <div className="pad">
          <h5>Failed checks ({detail.findings.length})</h5>
          <Table head={['Attribute', 'Severity', 'Value', 'Expected', 'Reason', 'Source']}
            rows={detail.findings.map((x) => [x.column, x.severity, x.value, x.expected, x.reason, x.source])} />
          {detail.related.length > 0 && <><h5>Related records</h5>
            <Table head={['Column', 'Table', 'Record']} rows={detail.related.map((x) => [x.column, x.table, Object.values(x.record).filter(Boolean).join(' · ')])} /></>}
          <h5>All fields</h5>
          <Table head={['Column', 'Value']} rows={Object.entries(detail.record)} />
        </div>
      </div>}
    </div>
  )
}
