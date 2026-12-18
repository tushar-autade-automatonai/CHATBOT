import React, { useEffect, useRef, useState } from 'react'
import { api, dataChanged, exportTable, fmt } from './api.js'
import ChatMap from './ChatMap.jsx'
import PreviewCard from './PreviewCard.jsx'

const render = (t) =>
  t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/```sql\n([\s\S]*?)```/g, '<pre>$1</pre>')
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>')

const CHIPS = [
  'Show the complete hierarchy of Pannalalnagar substation',
  'Find cut points in 11KV CHETNA feeder',
  'Show all DTCs and their outgoing LT lines in 11 kV DUDH DAIRY feeder',
  'Check missing attributes for all poles in Pannalalnagar substation',
  'Find trees within the configured safety distance of HT lines in Pannalalnagar substation',
  'Show span anomalies and gps correction suggestions in POLE FACTORY substation',
  'Move pole asset 68 to latitude 19.874177 and longitude 75.331529',
  'Undo my last change',
  'Show my changes',
  'HT poles of 11KV CHETNA feeder',
  'Which HT pole feeds MANTRI DP DTC?',
  'Which DTC under 11KV CHETNA has the most LT poles?',
  'Count rusted poles under 11KV CHETNA feeder',
  'Show all feeders under Pannalalnagar substation',
  'How many HT and LT poles are connected to Vishwarup Hall DTC?',
  'Identify orphan poles in Pannalalnagar substation',
  'Show the complete diagram of Pannalalnagar substation',
  'किती फीडर 33KV PANNALALNAGAR उपकेंद्र अंतर्गत आहेत?',
]

function DataTable({ t }) {
  const [open, setOpen] = useState(false)
  if (!t || !t.rows?.length) return null
  const rows = open ? t.rows : t.rows.slice(0, 8)
  return (
    <div className="tbl">
      <div className="tbl-scroll">
        <table>
          <thead><tr>{t.columns.map((c, i) => <th key={i}>{c}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j}>{typeof v === 'number' ? fmt(v) : v === null ? '–' : String(v)}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <div className="tbl-foot">
        {t.rows.length > 8 && <a onClick={() => setOpen(!open)}>{open ? 'Show fewer' : `Show all ${t.rows.length} rows`}</a>}
        {t.truncated && <span className="muted"> · result capped at the row limit</span>}
        <span className="tbl-x"><a onClick={() => exportTable(t, 'csv')}>⬇ CSV</a> · <a onClick={() => exportTable(t, 'xlsx')}>⬇ Excel</a></span>
      </div>
    </div>
  )
}

function Bubble({ m, onDiagram, onMap, onHierarchy }) {
  const [sql, setSql] = useState(false)
  if (m.role === 'user') return <div className="msg user"><div className="bubble">{m.text}</div></div>
  return (
    <div className="msg bot">
      <div className="bubble">
        <div dangerouslySetInnerHTML={{ __html: render(m.text) }} />
        {m.pending?.pending_id ? <PreviewCard preview={m.pending} /> : <DataTable t={m.table} />}
        {m.diagram && <button className="btn" onClick={() => onDiagram(m.diagram)}>🕸️ Open interactive diagram</button>}
        {m.map && !m.map.analysis && !m.pending && <ChatMap req={m.map} />}
        {m.map && <button className="btn" onClick={() => onMap(m.map)}>🗺️ {m.map.analysis ? 'Show on GIS map' : m.map.compare ? 'Show before / after on GIS map' : 'Open in GIS map'}</button>}
        {m.hierarchy && <button className="btn" style={{ marginLeft: 8 }} onClick={() => onHierarchy(m.hierarchy)}>🌳 Open hierarchy tables</button>}
        {m.sql?.length > 0 && (
          <div className="sqlbox">
            <a onClick={() => setSql(!sql)}>{sql ? '▾' : '▸'} SQL & tables used</a>
            {sql && (<>
              <div className="muted">Tables: {m.tables?.join(', ') || '–'}</div>
              {m.sql.map((s, i) => <code key={i}>{s}</code>)}
            </>)}
          </div>
        )}
        {m.mode && <div className="mode">{m.mode === 'llm' ? 'AI' : m.mode.startsWith('rules') ? 'rule engine' : m.mode}</div>}
      </div>
    </div>
  )
}

export default function Chat({ onDiagram, onMap, onHierarchy }) {
  const [msgs, setMsgs] = useState([{ role: 'bot', text: 'Ask me about substations, feeders, DTCs, poles and their connections — in English or मराठी.\nTry **"Show the complete diagram of Pannalalnagar substation"**.' }])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [sid, setSid] = useState(null)
  const end = useRef()
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, busy])

  async function send(q) {
    q = (q ?? text).trim()
    if (!q || busy) return
    setMsgs((m) => [...m, { role: 'user', text: q }])
    setText(''); setBusy(true)
    try {
      const r = await api.chat(q, sid)
      setSid(r.session_id)
      setMsgs((m) => [...m, { role: 'bot', text: r.answer, table: r.table, diagram: r.diagram, map: r.map, hierarchy: r.hierarchy, sql: r.sql, tables: r.tables, mode: r.mode, pending: r.pending }])
      if (r.diagram && !r.map) onDiagram(r.diagram)
      if (r.refresh) dataChanged({ map: r.map?.compare })
    } catch (e) {
      setMsgs((m) => [...m, { role: 'bot', text: `Sorry — ${e.message}` }])
    } finally { setBusy(false) }
  }

  return (
    <div className="panel chat">
      <div className="chat-scroll">
        {msgs.map((m, i) => <Bubble key={i} m={m} onDiagram={onDiagram} onMap={onMap} onHierarchy={onHierarchy} />)}
        {busy && <div className="msg bot"><div className="bubble typing"><span /><span /><span /></div></div>}
        <div ref={end} />
      </div>
      <div className="chips">{CHIPS.map((c) => <button key={c} className="chip" onClick={() => send(c)}>{c}</button>)}</div>
      <div className="composer">
        <input value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} placeholder="Ask about the network… / नेटवर्कबद्दल विचारा…" />
        <button onClick={() => send()} disabled={busy}>Send</button>
      </div>
    </div>
  )
}
