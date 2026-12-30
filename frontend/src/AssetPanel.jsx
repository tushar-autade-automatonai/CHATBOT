import React, { useEffect, useMemo, useState } from 'react'
import { api, dataChanged, session } from './api.js'
import PreviewCard, { SavedChange } from './PreviewCard.jsx'

const show = (v) => (v === null || v === undefined || v === '' ? '–' : typeof v === 'boolean' ? (v ? 'yes' : 'no') : String(v))
const t16 = (s) => String(s || '').replace('T', ' ').slice(0, 16)
const HIDE = new Set(['tiles_data'])

function KV({ obj, empty }) {
  if (!obj) return null
  const rows = Object.entries(obj).filter(([k, v]) => !HIDE.has(k) && (empty || (v !== null && v !== '' && v !== undefined)))
  return <table className="kv"><tbody>{rows.map(([k, v]) => <tr key={k}><td>{k}</td><td>{show(v)}</td></tr>)}</tbody></table>
}

function ConnectionCheck({ source }) {
  const [target, setTarget] = useState('')
  const [relation, setRelation] = useState('connection')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)

  async function check(event) {
    event.preventDefault()
    setBusy(true)
    try {
      setResult(await api.topology(source, target, relation))
    } catch (e) {
      setResult({ blocked: true, reason: e.message })
    } finally { setBusy(false) }
  }

  return <form onSubmit={check}>
    <h5>Check a proposed link</h5>
    <select className="inp" disabled={busy} value={relation} onChange={e => { setRelation(e.target.value); setResult(null) }}>
      <option value="connection">Outgoing connection from #{source}</option>
      <option value="parent">Child asset under #{source}</option>
    </select>
    <div className="ap-row">
      <input className="inp" type="number" min="1" required disabled={busy} placeholder="Target asset ID"
        value={target} onChange={e => { setTarget(e.target.value); setResult(null) }} />
      <button type="submit" className="btn sm" disabled={!target || busy}>{busy ? 'Checking…' : 'Check'}</button>
    </div>
    {result && <div role="status" className={result.blocked ? 'pv-err' : 'pv-ok'}>
      {result.reason || 'No violation found in the recorded data.'} No changes made.
    </div>}
  </form>
}

// Selected asset: complete attributes, connections, history and (Editor/Admin) audited editing.
export default function AssetPanel({ assetId, dragLL, dragging, onDrag, onPropose, onHighlight, onTrace, onMeasure, onFocus, onClose, feeders }) {
  const [d, setD] = useState(null)
  const [err, setErr] = useState(null)
  const [tab, setTab] = useState('overview')
  const [empty, setEmpty] = useState(false)
  const [lat, setLat] = useState('')
  const [lon, setLon] = useState('')
  const [field, setField] = useState('')
  const [val, setVal] = useState('')
  const [fields, setFields] = useState({})
  const [pv, setPv] = useState(null)
  const [saved, setSaved] = useState(null)
  const version = React.useRef(0)
  const lastDrop = React.useRef(null)
  useEffect(() => () => { version.current++ }, [])
  const [busy, setBusy] = useState(false)
  const [mapTo, setMapTo] = useState({ dtc: '', feeder: '' })
  const [msg, setMsg] = useState(null)
  const user = session.user()
  const canEdit = user && (user.role === 'editor' || user.role === 'admin')

  const load = () => api.asset(assetId).then((x) => {
    setD(x); setErr(null)
    setLat(x.asset.latitude ?? ''); setLon(x.asset.longitude ?? '')
  }).catch((e) => setErr(e.message))
  useEffect(() => { setD(null); setPv(null); setMsg(null); load() }, [assetId])
  useEffect(() => {
    const f = () => load()
    window.addEventListener('msedcl:data-changed', f)
    return () => window.removeEventListener('msedcl:data-changed', f)
  }, [assetId])
  function discard() {
    version.current++
    if (pv?.pending_id) api.cancel(pv.pending_id).catch(() => {})
    setPv(null); setBusy(false); setMsg(null)
    onPropose(null)
  }
  useEffect(() => {
    if (dragging) {
      discard()
      setTab('edit')
    }
  }, [dragging])
  useEffect(() => {
    if (!d || !dragLL || lastDrop.current === dragLL) return
    lastDrop.current = dragLL
    setLat(dragLL[0].toFixed(8)); setLon(dragLL[1].toFixed(8)); setTab('edit')
    preview({ op: 'move_asset', asset_id: assetId, lat: dragLL[0], lon: dragLL[1], note: 'map: proposed pole position' })
  }, [dragLL, d])
  const table = d?.pole ? 'pole_asset' : d?.dtc ? 'distribution_transformer_master' : null
  useEffect(() => {
    if (table && !fields[table]) api.fields(table).then((f) => setFields((o) => ({ ...o, [table]: f }))).catch(() => {})
  }, [table])
  const fdef = useMemo(() => (fields[table] || []).find((f) => f.field === field), [fields, table, field])
  const cur = field && (d?.pole?.[field] ?? d?.dtc?.[field])

  async function preview(body) {
    discard()
    const current = version.current
    setBusy(true)
    try {
      const p = await api.preview(body)
      if (version.current !== current) {
        if (p.pending_id) api.cancel(p.pending_id).catch(() => {})
        return
      }
      setPv(p)
      if (!p.blocked && body.op === 'move_asset') onPropose(p.map)
    } catch (e) { if (version.current === current) setMsg(e.message) } finally { if (version.current === current) setBusy(false) }
  }
  async function flip(t, kind) {
    try {
      const r = await (kind === 'undo' ? api.undo(t.txn_id) : api.redo(t.txn_id))
      setMsg(`${kind === 'undo' ? 'Undone' : 'Redone'}: ${r.summary}`)
      dataChanged(r)
    } catch (e) { setMsg(e.message) }
  }

  if (err) return <div className="ap"><div className="pv-err">{err}</div><a onClick={onClose}>close</a></div>
  if (!d) return <div className="ap muted">loading asset {assetId}…</div>
  const a = d.asset
  const conns = d.connections.filter((c) => !c.deleted)
  const nIn = conns.filter((c) => c.direction === 'incoming').length
  return (
    <div className="ap">
      <div className="ap-h">
        <div><div className="gp-t">{d.kind ? `${d.kind} pole` : a.asset_type_code} · asset {a.id}</div><b>{d.label}</b></div>
        <a onClick={onClose}>✕</a>
      </div>
      <div className="ap-tabs">
        {['overview', 'attributes', 'connections', 'history', 'edit'].map((t) => <a key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t}{t === 'connections' ? ` (${conns.length})` : ''}</a>)}
      </div>
      {tab === 'overview' && (
        <div className="ap-b">
          <table className="kv"><tbody>
            <tr><td>NIN</td><td>{show(a.nin)}</td></tr>
            <tr><td>Latitude, longitude</td><td>{show(a.latitude)}, {show(a.longitude)}</td></tr>
            {d.site && <>
              <tr><td>Substation</td><td>{show(d.site.substation)}</td></tr>
              <tr><td>Feeder</td><td>{show(d.site.feeder)}</td></tr>
              <tr><td>DTC</td><td>{d.site.dtc ? `${d.site.dtc} (${d.site.dtc_code})` : '–'}</td></tr>
              <tr><td>Site</td><td>#{d.site.id} · {d.site.assets_on_site} asset(s){d.site.deleted ? ' · DELETED site' : ''}</td></tr>
            </>}
            <tr><td>Connections</td><td>{nIn} incoming · {conns.length - nIn} outgoing (recorded direction)</td></tr>
            {d.pole && <tr><td>Pole</td><td>{[d.pole.pole_category, d.pole.voltage_level, d.pole.pole_type, d.pole.pole_height && `${d.pole.pole_height} m`, d.pole.pole_condition].filter(Boolean).join(' · ')}</td></tr>}
            {d.dtc && <tr><td>DTC</td><td>{[d.dtc.dtc_name, d.dtc.dtc_code, d.dtc.capacity && `${d.dtc.capacity} kVA`].filter(Boolean).join(' · ')}</td></tr>}
          </tbody></table>
          <div className="ap-btns">
            {d.pole && <button className="btn ok" onClick={() => { setTab('edit'); onDrag(true) }}>✥ Move pole</button>}
            <button className="btn sm" onClick={() => onHighlight(d)}>⇄ Highlight connections</button>
            <button className="btn sm" onClick={() => onTrace(a.id)}>⚡ Trace to source / downstream</button>
            <button className="btn sm" onClick={() => onMeasure(a.id)}>📏 Measure to…</button>
          </div>
        </div>
      )}
      {tab === 'attributes' && (
        <div className="ap-b">
          <label className="muted small"><input type="checkbox" checked={empty} onChange={() => setEmpty(!empty)} /> show empty attributes</label>
          {d.pole && <><h5>Pole attributes (pole_asset)</h5><KV obj={d.pole} empty={empty} /></>}
          {d.dtc && <><h5>DTC attributes (distribution_transformer_master)</h5><KV obj={d.dtc} empty={empty} /></>}
          <h5>Asset record (assets)</h5><KV obj={a} empty={empty} />
          {d.site && <><h5>Site mapping (sites)</h5><KV obj={d.site} empty={empty} /></>}
        </div>
      )}
      {tab === 'connections' && (
        <div className="ap-b">
          <ConnectionCheck key={a.id} source={a.id} />
          <table className="kv"><thead><tr><th>dir.</th><th>connected to</th><th>type</th><th>kV</th><th>id</th></tr></thead><tbody>
            {d.connections.map((c) => (
              <tr key={c.id} className={c.deleted ? 'del' : ''}>
                <td className={c.direction === 'outgoing' ? 'out' : 'in'}>{c.direction === 'outgoing' ? '→ out' : '← in'}</td>
                <td><a onClick={() => onFocus(c.other)}>{c.other_label}</a></td><td>{c.connection_type}</td><td>{c.voltage_level}</td><td>{c.id}{c.deleted ? ' (deleted)' : ''}</td>
              </tr>))}
          </tbody></table>
          {!d.connections.length && <div className="muted">No connection record — this asset is disconnected in the database.</div>}
        </div>
      )}
      {tab === 'history' && (
        <div className="ap-b">
          {d.history === null && <div className="muted">History not available (run tools/apply_migrations.sh).</div>}
          {d.history?.length === 0 && <div className="muted">No modifications recorded for this asset.</div>}
          {d.history?.map((t) => (
            <div key={t.txn_id} className={`chg ${t.state}`}>
              <div className="chg-h"><code>{t.txn_id.slice(0, 8)}</code><span className={`st st-${t.state}`}>{t.state}</span><span className="chg-s">{t.summary}</span>
                <span className="muted small">{t16(t.created_at)} · {t.actor}</span>
                {user && (user.role === 'admin' || t.actor === user.username) && (t.state === 'applied'
                  ? <button className="btn sm" onClick={() => flip(t, 'undo')}>↩ Undo</button> : <button className="btn sm" onClick={() => flip(t, 'redo')}>↪ Redo</button>)}
              </div>
              <table className="chg-t"><tbody>{t.items.filter((i) => i.asset_id === a.id).flatMap((it) => Object.keys(it.new_values).map((c) => (
                <tr key={it.seq + c}><td>{it.table_name}.{c}</td><td className="old">{show(it.old_values[c])}</td><td className="new">{show(it.new_values[c])}</td></tr>)))}</tbody></table>
            </div>))}
        </div>
      )}
      {tab === 'edit' && (
        <div className="ap-b">
          {!canEdit && <div className="pv-lock">🔒 Sign in as an Editor or Administrator to change data. You can still preview a change.</div>}
          {saved && <SavedChange key={saved} txn={saved} />}
          <h5>Location</h5>
          {dragging && <div role="status">Drag the yellow marker and release to preview. Nothing is saved until you confirm.</div>}
          <div className="ap-row">
            <input className="inp" aria-label="Latitude" disabled={dragging || busy} value={lat} onChange={(e) => { discard(); setLat(e.target.value) }} placeholder="latitude" />
            <input className="inp" aria-label="Longitude" disabled={dragging || busy} value={lon} onChange={(e) => { discard(); setLon(e.target.value) }} placeholder="longitude" />
          </div>
          <div className="ap-row">
            <button className={`btn sm ${dragging ? 'on' : ''}`} disabled={busy} onClick={() => onDrag(!dragging)}>{dragging ? 'Cancel drag' : '✥ Drag on map'}</button>
            <button className="btn sm" disabled={dragging || busy || !String(lat).trim() || !String(lon).trim() || !Number.isFinite(Number(lat)) || !Number.isFinite(Number(lon))} onClick={() => preview({ op: 'move_asset', asset_id: a.id, lat: Number(lat), lon: Number(lon), note: 'map: location edit' })}>Preview move</button>
          </div>
          {busy && <div role="status">Checking changes…</div>}
          {msg && <div className="pv-err">{msg}</div>}
          {pv && <PreviewCard key={pv.pending_id} preview={pv} compact onDone={(r) => {
            setPv(null); onDrag(false)
            if (r) setSaved(r.txn_id)
            else {
              onPropose(null)
              setLat(a.latitude ?? ''); setLon(a.longitude ?? '')
            }
          }} />}
          {!dragging && table && <>
            <h5>Attribute</h5>
            <div className="ap-row">
              <select className="inp" value={field} onChange={(e) => { setField(e.target.value); setVal('') }}>
                <option value="">— field —</option>
                {(fields[table] || []).map((f) => <option key={f.field} value={f.field}>{f.field}</option>)}
              </select>
              <input className="inp" list="ap-vals" value={val} onChange={(e) => setVal(e.target.value)} placeholder={fdef ? `${fdef.type}${cur != null ? ` (now: ${show(cur)})` : ''}` : 'value'} />
              <datalist id="ap-vals">{(fdef?.values || (fdef?.type === 'bool' ? ['true', 'false'] : [])).map((v) => <option key={v} value={v} />)}</datalist>
            </div>
            <button className="btn sm" disabled={!field || busy} onClick={() => preview({ op: 'set_attribute', kind: d.pole ? 'pole' : 'dtc', target_id: d.pole ? a.id : d.dtc.id, fields: { [field]: val }, note: `map: set ${field}` })}>Preview attribute change</button>
          </>}
          {!dragging && (d.pole || d.dtc) && <>
            <h5>{d.pole ? 'Mapping (pole → DTC / feeder)' : 'Mapping (DTC → feeder)'}</h5>
            <div className="ap-row">
              {d.pole && <input className="inp" value={mapTo.dtc} onChange={(e) => setMapTo({ ...mapTo, dtc: e.target.value, feeder: '' })} placeholder="DTC id" />}
              <select className="inp" value={mapTo.feeder} onChange={(e) => setMapTo({ ...mapTo, feeder: e.target.value, dtc: '' })}>
                <option value="">— feeder —</option>{(feeders || []).map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
              </select>
            </div>
            <button className="btn sm" disabled={busy || !(mapTo.dtc || mapTo.feeder)} onClick={() => preview(d.pole
              ? { op: 'map_pole', asset_id: a.id, dtc_id: mapTo.dtc ? Number(mapTo.dtc) : null, feeder_id: mapTo.feeder ? Number(mapTo.feeder) : null, note: 'map: mapping change' }
              : { op: 'map_dtc_feeder', dtc_id: d.dtc.id, feeder_id: Number(mapTo.feeder), note: 'map: DTC feeder change' })}>Preview mapping change</button>
          </>}

        </div>
      )}
      {msg && tab !== 'edit' && <div className="pv-ok">{msg}</div>}
    </div>
  )
}
