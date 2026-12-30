import React, { useEffect, useRef, useState } from 'react'
import { api, dataChanged, exportTable, fmt } from './api.js'
import Icon from './Icon.jsx'
import ChatMap from './ChatMap.jsx'
import PreviewCard, { SavedChange } from './PreviewCard.jsx'

const render = (t) =>
  t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/```sql\n([\s\S]*?)```/g, '<pre>$1</pre>')
    .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\n/g, '<br>')

const STARTERS = [
  ['pole', 'Pole conditions', 'Show bent poles in Pannalalnagar substation'],
  ['diagram', 'Station profile', 'Show Pannalalnagar substation details'],
  ['bolt', 'Electrical concepts', 'How does a 33/11 kV substation work?'],
]

const CHIPS = [
  STARTERS[0][2],
  'Show Pannalalnagar substation details',
  'Electrical concepts',
  'How do I move a pole on the map?',
  'Move pole asset 68 on map',
  'Shift pole asset 68 by 5 metres east',
  'Explain substation equipment',
  'What is a 33/11 kV substation?',
  'Calculate 100 kVA at PF 0.8',
  'Show pole condition breakdown',
  'Analyze the complete Motibag substation network',
  'Find disconnected HT poles in Motibag substation and show them on the map',
  'Generate a feeder-wise electrical network report',
  'Find incorrect latitude and longitude values',
  'Find duplicate NIN values',
  'Show all poles where mandatory attributes are missing',
  'Find DTCs mapped to the wrong substation',
  'Validate all columns of pole_asset',
  'Which columns are not documented?',
  'Show orphan poles',
  'Show orphan poles without images',
  'Show orphan images',
  'Show images of pole asset 68',
  'Count HT poles taller than 9 m',
  'List substations with more than 5 feeders',
  'फीडर म्हणजे काय?',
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

const columnName = (name) => ({nin: 'NIN', pole_no: 'Pole no.', pole_condition: 'Condition', kind: 'Type', feeder: 'Feeder'})[name] ?? name

function DataTable({ t }) {
  const [open, setOpen] = useState(false)
  if (!t || !t.rows?.length) return null
  const rows = open ? t.rows : t.rows.slice(0, 8)
  return (
    <div className={t.rows.length === 1 ? "tbl single-record" : "tbl"}>
      <div className="tbl-scroll">
        <table>
          <thead><tr>{t.columns.map((c, i) => <th key={i}>{columnName(c)}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} data-label={columnName(t.columns[j])}>{typeof v === 'number' ? fmt(v) : v === null ? '–' : String(v)}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <div className="tbl-foot">
        {t.rows.length > 8 && <a onClick={() => setOpen(!open)}>{open ? 'Show fewer' : `Show all ${t.rows.length} loaded rows`}</a>}
        {t.truncated && <span className="muted"> · result capped at the row limit</span>}
        <span className="tbl-x"><a onClick={() => exportTable(t, 'csv')}>⬇ CSV</a> · <a onClick={() => exportTable(t, 'xlsx')}>⬇ Excel</a></span>
      </div>
    </div>
  )
}

function Evidence({ info, send, busy }) {
  return (
    <div className="evidence">
      <details>
        <summary>{info.agent} · {info.source}</summary>
        <ul>{info.steps.map((step, i) => <li key={i}>{step}</li>)}</ul>
      </details>
      {info.suggestions?.length > 0 && <div className="next-questions">
        {info.suggestions.map(q => <button key={q} className="chip" disabled={busy} onClick={() => send(q)}>{q}</button>)}
      </div>}
    </div>
  )
}

function Bubble({ m, onDiagram, onMap, onHierarchy, send, busy }) {
  const [sql, setSql] = useState(false)
  if (m.role === 'user') return <div className="msg user"><div className="bubble">{m.text}</div></div>
  return (
    <div className="msg bot">
      <div className="bubble">
        {m.evidence?.filters && <div className="applied-filters">{m.evidence.filters.map(([label,value]) =>
          <span key={label}>{label} <strong>{value}</strong></span>)}</div>}
        <div dangerouslySetInnerHTML={{ __html: render(m.text) }} />
        {m.pending?.pending_id ? <PreviewCard preview={m.pending} /> : <DataTable t={m.table} />}
        {m.savedTxn && <SavedChange txn={m.savedTxn} />}
        {m.files?.map(x => <a key={x.name} className="btn" style={{ marginRight: 8, display: 'inline-block', textDecoration: 'none' }} href={x.url} download>⬇ {x.title} ({x.name.split('.').pop()})</a>)}
        {m.diagram && <button className="btn" onClick={() => onDiagram(m.diagram)}>🕸️ Open interactive diagram</button>}
        {m.map && !m.map.move_pole && !m.map.analysis && !m.pending && <ChatMap req={m.map} />}
        {m.map && <button className="btn" onClick={() => onMap(m.map)}>🗺️ {m.map.move_pole ? `Move pole #${m.map.focus_asset_id} on map` : m.map.analysis ? 'Show on GIS map' : m.map.compare ? 'Show before / after on GIS map' : 'Open in GIS map'}</button>}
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
        {m.evidence ? <Evidence info={m.evidence} send={send} busy={busy} /> : m.mode && <div className="mode">{m.mode === 'llm' ? 'AI' : m.mode.startsWith('rules') ? 'rule engine' : m.mode}</div>}
      </div>
    </div>
  )
}

export default function Chat({ onDiagram, onMap, onHierarchy }) {
  const [msgs, setMsgs] = useState([])
  const [text, setText] = useState('')
  const [expanded, setExpanded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [sid, setSid] = useState(null)
  const scrollArea = useRef()
  const [steps, setSteps] = useState([])
  useEffect(() => {
    const area = scrollArea.current
    if (msgs.length && area) area.scrollTo({ top: area.scrollHeight, behavior: 'smooth' })
  }, [msgs, busy])

  async function send(q) {
    q = (q ?? text).trim()
    if (!q || busy) return
    setMsgs((m) => [...m, { role: 'user', text: q }])
    setText(''); setBusy(true); setExpanded(false); setSteps([])
    try {
      const r = await api.chatStream(q, sid, (e) => {
        if (e.type === 'step') setSteps((all) => [...all.filter(s => s.agent !== e.agent || s.action !== e.action), e])
      })
      setSid(r.session_id)
      setMsgs((m) => [...m.map(item => r.resolved_preview && item.pending?.pending_id === r.resolved_preview
        ? { ...item, pending: null, table: null, map: null, text: 'Preview closed.' } : item),
        { role: 'bot', text: r.answer, savedTxn: r.saved_txn, table: r.table, diagram: r.diagram, map: r.map, hierarchy: r.hierarchy, sql: r.sql, tables: r.tables, mode: r.mode, evidence: r.evidence, pending: r.pending, files: r.files }])
      if (r.diagram && !r.map) onDiagram(r.diagram)
      if (r.refresh) dataChanged({ map: r.map?.compare, ...r.change })
    } catch (e) {
      setMsgs((m) => [...m, { role: 'bot', text: `Sorry — ${e.message}` }])
    } finally { setBusy(false) }
  }

  return (
    <div className="panel chat">
      <div className="chat-scroll" ref={scrollArea}>
        {!msgs.length && <section className="welcome">
          <div className="welcome-mark"><Icon name="bolt" size={34} /></div>
          <h2>Explore your network</h2>
          <p>Ask about assets, connections or electrical concepts in English or मराठी.</p>
          <div className="starters">
            {STARTERS.map(([icon,title,prompt]) => <button key={title} onClick={() => send(prompt)}>
              <span><Icon name={icon} size={20} />{title}<Icon name="arrow" size={15} /></span>{prompt}
            </button>)}
          </div>
        </section>}
        {msgs.map((m, i) => <Bubble send={send} busy={busy} key={i} m={m} onDiagram={onDiagram} onMap={onMap} onHierarchy={onHierarchy} />)}
        {busy && <div className="msg bot"><div className="bubble">
          {steps.map(s => <div key={s.agent + s.action} className="muted">{s.status === 'running' ? '⏳' : s.status === 'failed' ? '✗' : '✓'} {s.agent}: {s.action.replace(/_/g, ' ')}{s.ms != null && ` (${s.ms} ms)`}</div>)}
          <div className="typing"><span /><span /><span /></div>
        </div></div>}
      </div>
      <div className="chips">
        <button className="chip" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? 'Fewer examples' : 'More examples'}</button>
        {(expanded ? CHIPS : msgs.length ? CHIPS.slice(0, 3) : []).map(c => <button key={c} className="chip" disabled={busy} onClick={() => send(c)}>{c}</button>)}
      </div>
      <div className="composer">
        <input aria-label="Ask the network assistant" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} placeholder="Ask about the network… / नेटवर्कबद्दल विचारा…" />
        <button aria-label="Send" title="Send" onClick={() => send()} disabled={busy || !text.trim()}><Icon name="send" size={21} /></button>
      </div>
    </div>
  )
}
