import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import Dashboard from './Dashboard.jsx'
import Chat from './Chat.jsx'
import NetworkDiagram from './NetworkDiagram.jsx'
import GisMap from './GisMap.jsx'
import HierarchyView from './HierarchyView.jsx'
import Changes from './Changes.jsx'
import Login from './Login.jsx'
import Icon from './Icon.jsx'
import DataQuality from './DataQuality.jsx'
import AgentDashboard from './AgentDashboard.jsx'
import './glass.css'

const TABS = [
  ['chat', 'Assistant'],
  ['diagram', 'Network Diagram'],
  ['map', 'GIS Map'],
  ['hierarchy', 'Hierarchy'],
  ['dashboard', 'Dashboard'],
  ['quality', 'Data Quality'],
  ['agents', 'Agents'],
  ['changes', 'Changes & Undo'],
]

class Boundary extends React.Component {
  state = { err: null }
  static getDerivedStateFromError(err) { return { err } }
  render() {
    if (this.state.err) return <div className="empty">Something went wrong in this panel ({String(this.state.err.message)}). <a onClick={() => this.setState({ err: null })}>Retry</a></div>
    return this.props.children
  }
}

export default function App() {
  const [tab, setTab] = useState('chat')
  const [diagram, setDiagram] = useState(null) // {substation_id, name, focus_dtc_id}
  const [mapReq, setMapReq] = useState(null)   // {substation_id, feeder_id, dtc_id, focus_asset_id, name}
  const [hierReq, setHierReq] = useState(null)
  const [health, setHealth] = useState(null)

  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth({ status: 'down' }))
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  const openDiagram = (d) => { setDiagram(d); setTab('diagram') }
  const openMap = (m) => { setMapReq({ ...m }); setTab('map') }
  const openHier = (h) => { setHierReq({ ...h }); setTab('hierarchy') }
  const ok = health?.status === 'ok'

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark"><Icon name="bolt" size={23} /></span><div><h1>MSEDCL</h1><p>Network Assistant</p></div></div>
        <nav>
          {TABS.map(([k, label]) => (
            <button key={k} aria-current={tab === k ? "page" : undefined} className={tab === k ? 'active' : ''} onClick={() => setTab(k)}><Icon name={k} />{label}</button>
          ))}
        </nav>
        <div className="side-foot">
          <div>Mode: <b>{health?.mode === 'llm' ? 'AI (Claude + tools)' : health?.mode === 'rules + local LLM' ? 'Rules + local LLM' : 'Rule engine'}</b></div>
          {health?.llm?.model && <div className="muted">Local model: {health.llm.model} {health.llm.ready ? '✓' : '(not running)'}</div>}
          <div className="muted">DB: {health?.db_name || '–'} · {health?.editing?.enabled ? `audited editing on (${health.editing.changes_logged} changes logged)` : 'read-only'}</div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="crumbs"><Icon name={tab} /> {TABS.find((t) => t[0] === tab)[1]}</div>
          <div className="row-gap"><Login /><span className={`pill ${ok ? 'live' : 'off'}`}><i />{ok ? 'LIVE' : 'OFFLINE'}</span></div>
        </header>
        <main className="content">
          <div className={`fill pane ${tab !== 'chat' ? 'off' : ''}`}><Boundary><Chat onDiagram={openDiagram} onMap={openMap} onHierarchy={openHier} /></Boundary></div>
          <div className={`fill pane ${tab !== 'diagram' ? 'off' : ''}`}><Boundary><NetworkDiagram request={diagram} active={tab === 'diagram'} /></Boundary></div>
          <div className={`fill pane ${tab !== 'map' ? 'off' : ''}`}><Boundary><GisMap request={mapReq} active={tab === 'map'} /></Boundary></div>
          <div className={`fill pane scroll ${tab !== 'hierarchy' ? 'off' : ''}`}><Boundary><HierarchyView request={hierReq} onMap={openMap} /></Boundary></div>
          <div className={`fill pane scroll ${tab !== 'quality' ? 'off' : ''}`}><Boundary><DataQuality active={tab === 'quality'} /></Boundary></div>
          <div className={`fill pane scroll ${tab !== 'agents' ? 'off' : ''}`}><Boundary><AgentDashboard active={tab === 'agents'} /></Boundary></div>
          <div className={`fill pane scroll ${tab !== 'changes' ? 'off' : ''}`}><Boundary><Changes active={tab === 'changes'} onMap={openMap} /></Boundary></div>
          <div className={`fill pane scroll ${tab !== 'dashboard' ? 'off' : ''}`}><Boundary><Dashboard onOpen={(id, name) => openDiagram({ substation_id: id, name })} onMap={openMap} /></Boundary></div>
        </main>
      </div>
    </div>
  )
}
