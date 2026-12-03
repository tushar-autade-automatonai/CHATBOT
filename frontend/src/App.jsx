import React, { useEffect, useState } from 'react'
import { api } from './api.js'
import Dashboard from './Dashboard.jsx'
import Chat from './Chat.jsx'
import NetworkDiagram from './NetworkDiagram.jsx'
import MapView from './MapView.jsx'

const TABS = [
  ['chat', '💬', 'Assistant'],
  ['diagram', '🕸️', 'Network Diagram'],
  ['map', '🗺️', 'Map'],
  ['dashboard', '📊', 'Dashboard'],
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
  const [mapReq, setMapReq] = useState(null)   // {substation_id, feeder_id, dtc_id, name}
  const [health, setHealth] = useState(null)

  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth({ status: 'down' }))
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  const openDiagram = (d) => { setDiagram(d); setTab('diagram') }
  const openMap = (m) => { setMapReq({ ...m }); setTab('map') }
  const ok = health?.status === 'ok'

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand"><h1>MSEDCL <span>NETWORK</span></h1><p>Electrical network data assistant</p></div>
        <nav>
          {TABS.map(([k, ico, label]) => (
            <a key={k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)}><span>{ico}</span>{label}</a>
          ))}
        </nav>
        <div className="side-foot">
          <div>Mode: <b>{health?.mode === 'llm' ? 'AI (LLM + tools)' : 'Rule engine'}</b></div>
          <div className="muted">Read-only database access</div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="crumbs">MSEDCL / {TABS.find((t) => t[0] === tab)[2]}</div>
          <span className={`pill ${ok ? 'live' : 'off'}`}><i />{ok ? 'LIVE' : 'OFFLINE'}</span>
        </header>
        <main className="content">
          <div className={`fill pane ${tab !== 'chat' ? 'off' : ''}`}><Boundary><Chat onDiagram={openDiagram} onMap={openMap} /></Boundary></div>
          <div className={`fill pane ${tab !== 'diagram' ? 'off' : ''}`}><Boundary><NetworkDiagram request={diagram} active={tab === 'diagram'} /></Boundary></div>
          <div className={`fill pane ${tab !== 'map' ? 'off' : ''}`}><Boundary><MapView request={mapReq} active={tab === 'map'} /></Boundary></div>
          <div className={`fill pane scroll ${tab !== 'dashboard' ? 'off' : ''}`}><Boundary><Dashboard onOpen={(id, name) => openDiagram({ substation_id: id, name })} onMap={openMap} /></Boundary></div>
        </main>
      </div>
    </div>
  )
}
