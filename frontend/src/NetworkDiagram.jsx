import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ReactFlow, ReactFlowProvider, Background, Controls, MiniMap, Handle, Position, MarkerType, useReactFlow } from '@xyflow/react'
import dagre from '@dagrejs/dagre'
import { api, fmt } from './api.js'

/* ------------------------------------------------------------------ node components */
const SIZE = { ss: [270, 104], f: [240, 92], d: [240, 96], g: [200, 60], fg: [210, 60], p: [200, 52], more: [160, 40] }

function Shell({ data, cls, children, toggle }) {
  const c = ['rf-node', cls, data.bad && 'bad', data.warn && 'warn', data.odd && 'odd', data.leaf && 'leaf', data.sel && 'sel'].filter(Boolean).join(' ')
  return (
    <div className={c}>
      <Handle type="target" position={Position.Left} />
      {children}
      {(cls === 'd' || cls.startsWith('p')) && (<>
        {/* second pair of handles on the right edge: asset-to-asset connections arc cleanly beside stacked nodes */}
        <Handle id="cs" type="source" position={Position.Right} style={{ top: '32%', opacity: 0 }} />
        <Handle id="ct" type="target" position={Position.Right} style={{ top: '68%', opacity: 0 }} />
      </>)}
      {toggle && <button className="tog" onClick={(e) => { e.stopPropagation(); data.onToggle() }} title={data.open ? 'Collapse' : 'Expand'}>{data.open ? '−' : '+'}</button>}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}

const Counts = ({ p }) => (
  <div className="counts">
    <span className="ht">HT {fmt(p.HT)}</span><span className="lt">LT {fmt(p.LT)}</span>
    {p['HT+LT'] > 0 && <span className="both">HT+LT {fmt(p['HT+LT'])}</span>}
    {p.UNSPECIFIED > 0 && <span className="unk">? {fmt(p.UNSPECIFIED)}</span>}
  </div>
)

const SubNode = ({ data }) => (
  <Shell data={data} cls="ss" toggle>
    <div className="kind">SUBSTATION</div><div className="name">{data.name}</div>
    <div className="meta">code {data.code} · {data.feeders} feeders · {fmt(data.dtcs)} DTCs</div>
    <Counts p={data.poles} />
  </Shell>
)
const FeederNode = ({ data }) => (
  <Shell data={data} cls="f" toggle={data.expandable}>
    <div className="kind">FEEDER {data.code}</div><div className="name">{data.name}</div>
    <div className="meta">{fmt(data.dtc_count)} DTCs · {fmt(data.poles.total)} poles{data.no_dtc && ' · no DTC'}</div>
    <Counts p={data.poles} />
  </Shell>
)
const DtcNode = ({ data }) => (
  <Shell data={data} cls="d" toggle={data.expandable}>
    <div className="kind">DTC {data.code}</div><div className="name">{data.name}</div>
    <div className="meta">{fmt(data.poles.total)} poles{data.orphan_poles > 0 && ` · ${data.orphan_poles} orphan`}{data.issueText && ` · ${data.issueText}`}</div>
    <Counts p={data.poles} />
  </Shell>
)
const GroupNode = ({ data }) => (
  <Shell data={data} cls={`g ${data.kindClass}`} toggle>
    <div className="name">{data.label}</div><div className="meta">{fmt(data.count)} poles{data.loading ? ' · loading…' : ''}</div>
  </Shell>
)
const PoleNode = ({ data }) => (
  <Shell data={data} cls={`p ${data.kindClass}`}>
    <div className="name">{data.nin}</div>
    <div className="meta">{data.pole_no ? `pole ${data.pole_no} · ` : ''}{data.kind}{data.status !== 'connected' ? ` · ${data.status}` : ''}</div>
  </Shell>
)
const MoreNode = ({ data }) => (
  <div className="rf-node more" onClick={data.onMore}><Handle type="target" position={Position.Left} />{data.loading ? 'loading…' : `+ load more (${fmt(data.remaining)})`}</div>
)
const nodeTypes = { ss: SubNode, f: FeederNode, d: DtcNode, g: GroupNode, fg: GroupNode, p: PoleNode, more: MoreNode }

/* ----------------------------------------------------------------------- layout */
function layout(nodes, edges) {
  const g = new dagre.graphlib.Graph()
  g.setGraph({ rankdir: 'LR', nodesep: 14, ranksep: 80, marginx: 20, marginy: 20 })
  g.setDefaultEdgeLabel(() => ({}))
  nodes.forEach((n) => { const [w, h] = SIZE[n.type]; g.setNode(n.id, { width: w, height: h }) })
  edges.filter((e) => e.data?.hier).forEach((e) => g.setEdge(e.source, e.target))
  dagre.layout(g)
  return nodes.map((n) => { const p = g.node(n.id), [w, h] = SIZE[n.type]; return { ...n, position: { x: p.x - w / 2, y: p.y - h / 2 } } })
}

const PAGE = 15 // poles fetched per click, so a branch stays readable
const KIND_ORDER = ['HT', 'HT+LT', 'LT', 'UNSPECIFIED']
const KIND_LABEL = { HT: 'HT poles', 'HT+LT': 'HT + LT poles', LT: 'LT poles', UNSPECIFIED: 'Unspecified poles' }
const kindClass = (k) => (k === 'HT' ? 'k-ht' : k === 'LT' ? 'k-lt' : k === 'HT+LT' ? 'k-both' : 'k-unk')
const ISSUE_TEXT = { no_poles: 'no poles', no_transformer_asset: 'no transformer asset', no_feeder: 'no feeder', orphan_poles: '' }

/* --------------------------------------------------------------------- component */
function Diagram({ request, active }) {
  const rf = useReactFlow()
  const [subs, setSubs] = useState([])
  const [q, setQ] = useState('')
  const [sid, setSid] = useState(null)
  const [tree, setTree] = useState(null)
  const [issues, setIssues] = useState(null)
  const [err, setErr] = useState(null)
  const [loading, setLoading] = useState(false)
  const [expanded, setExpanded] = useState(new Set())
  const [poles, setPoles] = useState({})        // group key -> {list, total, page, loading}
  const [conns, setConns] = useState({})        // connection id -> edge
  const [selected, setSelected] = useState(null)
  const [trace, setTrace] = useState(null)
  const [highlight, setHighlight] = useState(true)
  const fitNext = useRef(true)
  const focusRef = useRef(null)   // node whose branch should be brought into view

  useEffect(() => { api.substations('').then((s) => { setSubs(s); if (!sid && s[0] && !request) setSid(s[0].id) }).catch((e) => setErr(e.message)) }, [])
  useEffect(() => {
    const t = setTimeout(() => { if (q.trim().length > 1) api.substations(q.trim()).then(setSubs).catch(() => {}); else if (!q) api.substations('').then(setSubs).catch(() => {}) }, 300)
    return () => clearTimeout(t)
  }, [q])

  // chat can ask for a specific substation / DTC / feeder
  useEffect(() => {
    if (request?.substation_id) { setSid(request.substation_id); fitNext.current = true }
  }, [request])

  useEffect(() => {
    if (!sid) return
    setLoading(true); setErr(null); setTree(null); setIssues(null); setSelected(null); setTrace(null); setPoles({}); setConns({})
    Promise.all([api.tree(sid), api.issues(sid)]).then(([t, i]) => {
      setTree(t); setIssues(i)
      const open = new Set([`ss:${sid}`])
      if (request?.substation_id === sid) {
        const fid = request.focus_feeder_id, did = request.focus_dtc_id
        if (did) { const f = t.feeders.find((f) => f.dtcs.some((d) => d.id === did)); if (f) { open.add(`f:${f.id}`); open.add(`d:${did}`) } }
        else if (fid) open.add(`f:${fid}`)
      }
      setExpanded(open); fitNext.current = true
    }).catch((e) => setErr(e.message)).finally(() => setLoading(false))
  }, [sid])

  useEffect(() => { if (active) { fitNext.current = true; setTimeout(() => rf.fitView({ padding: 0.15, duration: 300 }), 80) } }, [active])

  /* ---- loading poles for a group */
  const loadGroup = useCallback(async (key, more = false) => {
    const cur = poles[key]
    if (cur?.loading) return
    const page = more && cur ? cur.page + 1 : 1
    setPoles((p) => ({ ...p, [key]: { ...(p[key] || { list: [], total: 0 }), loading: true, page } }))
    try {
      let r
      if (key.startsWith('fg:')) r = await api.feederPoles(Number(key.slice(3)), page, PAGE)
      else { const [, did, kind] = key.split(':'); r = await api.dtc(Number(did), kind, page, PAGE) }
      setPoles((p) => ({ ...p, [key]: { list: [...(more && p[key] ? p[key].list : []), ...r.poles], total: r.total, page, loading: false } }))
      setConns((c) => { const n = { ...c }; r.edges.forEach((e) => { n[e.id] = e }); return n })
    } catch (e) {
      setErr(e.message); setPoles((p) => ({ ...p, [key]: { ...(p[key] || { list: [], total: 0 }), loading: false } }))
    }
  }, [poles])

  const toggle = useCallback((id) => {
    setExpanded((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else { n.add(id); focusRef.current = id } return n })
    if ((id.startsWith('g:') || id.startsWith('fg:')) && !poles[id]) loadGroup(id)
  }, [poles, loadGroup])

  /* ---- build visible graph */
  const { nodes, edges } = useMemo(() => {
    if (!tree) return { nodes: [], edges: [] }
    const ns = [], es = [], assetNode = {}
    const sel = selected?.id
    const rootId = `ss:${tree.substation.id}`
    const hier = (a, b) => es.push({ id: `h:${a}>${b}`, source: a, target: b, type: 'smoothstep', data: { hier: true }, style: { stroke: '#2b4a6b', strokeWidth: 1.4 } })
    const S = tree.summary
    ns.push({ id: rootId, type: 'ss', draggable: true, data: { ...tree.substation, code: tree.substation.code, feeders: S.feeders, dtcs: S.dtcs, poles: S.poles, open: expanded.has(rootId), onToggle: () => toggle(rootId), sel: sel === rootId, kindRef: 'substation' } })
    if (expanded.has(rootId)) {
      tree.feeders.forEach((f) => {
        const fid = `f:${f.id}`, expandable = f.dtc_count > 0 || f.poles_direct.total > 0
        ns.push({ id: fid, type: 'f', data: { ...f, expandable, open: expanded.has(fid), onToggle: () => toggle(fid), no_dtc: f.issues.includes('no_dtc'), warn: highlight && f.issues.includes('no_dtc') && f.poles_direct.total === 0, sel: sel === fid } })
        hier(rootId, fid)
        if (!expanded.has(fid)) return
        f.dtcs.forEach((d) => {
          const did = `d:${d.id}`
          const kinds = KIND_ORDER.filter((k) => d.poles[k] > 0)
          const bad = highlight && (d.issues.includes('orphan_poles') || d.issues.includes('no_feeder'))
          const warn = highlight && !bad && (d.issues.includes('no_poles') || d.issues.includes('no_transformer_asset'))
          ns.push({ id: did, type: 'd', data: { ...d, expandable: kinds.length > 0, open: expanded.has(did), onToggle: () => toggle(did), bad, warn, sel: sel === did,
            leaf: false, issueText: d.issues.filter((i) => ISSUE_TEXT[i]).map((i) => ISSUE_TEXT[i]).join(', ') } })
          hier(fid, did)
          if (d.asset_id) assetNode[d.asset_id] = did
          if (!expanded.has(did)) return
          kinds.forEach((k) => {
            const gid = `g:${d.id}:${k}`, st = poles[gid]
            ns.push({ id: gid, type: 'g', data: { label: KIND_LABEL[k], count: d.poles[k], kindClass: kindClass(k), open: expanded.has(gid), loading: st?.loading, onToggle: () => toggle(gid), sel: sel === gid } })
            hier(did, gid)
            if (expanded.has(gid) && st) addPoles(gid, st)
          })
        })
        if (f.poles_direct.total > 0) {
          const gid = `fg:${f.id}`, st = poles[gid]
          ns.push({ id: gid, type: 'fg', data: { label: 'Poles on feeder (no DTC)', count: f.poles_direct.total, kindClass: 'k-ht', open: expanded.has(gid), loading: st?.loading, onToggle: () => toggle(gid), sel: sel === gid } })
          hier(fid, gid)
          if (expanded.has(gid) && st) addPoles(gid, st)
        }
      })
    }
    function addPoles(gid, st) {
      st.list.forEach((p) => {
        const pid = `p:${p.asset_id}`
        if (assetNode[p.asset_id]) return
        assetNode[p.asset_id] = pid
        const bad = highlight && p.status === 'orphan', odd = highlight && p.status === 'disconnected'
        ns.push({ id: pid, type: 'p', data: { ...p, kindClass: kindClass(p.kind), bad, odd, leaf: !!trace?.leafAssets?.has(p.asset_id), sel: sel === pid } })
        hier(gid, pid)
      })
      if (st.list.length < st.total) {
        const mid = `more:${gid}`
        ns.push({ id: mid, type: 'more', data: { remaining: st.total - st.list.length, loading: st.loading, onMore: () => loadGroup(gid, true) } })
        hier(gid, mid)
      }
    }
    // real asset-to-asset connections between visible nodes
    Object.values(conns).forEach((c) => {
      const a = assetNode[c.source], b = assetNode[c.target]
      if (!a || !b || a === b) return
      es.push({ id: `c:${c.id}`, source: a, target: b, sourceHandle: 'cs', targetHandle: 'ct', type: 'smoothstep', animated: false,
        label: c.ctype === 'Underground' ? 'UG' : undefined,
        markerEnd: { type: MarkerType.ArrowClosed, width: 12, height: 12, color: c.deleted ? '#ef4444' : '#1da1f2' },
        style: { stroke: c.deleted ? '#ef4444' : '#1da1f2', strokeWidth: 1.6, strokeDasharray: c.deleted ? '5 4' : undefined }, data: { conn: true, deleted: c.deleted } })
    })
    return { nodes: layout(ns, es), edges: es }
  }, [tree, expanded, poles, conns, selected, highlight, trace])

  useEffect(() => {
    if (!nodes.length) return
    if (fitNext.current) { fitNext.current = false; focusRef.current = null; setTimeout(() => rf.fitView({ padding: 0.15, duration: 400 }), 60); return }
    const fid = focusRef.current
    if (fid) {
      const me = nodes.find((n) => n.id === fid)
      if (me?.data?.loading) return                       // wait until the poles have arrived
      focusRef.current = null
      const kids = new Set([fid]); let grew = true           // the branch = node + its hierarchy descendants
      while (grew) { grew = false; edges.forEach((e) => { if (e.data?.hier && kids.has(e.source) && !kids.has(e.target)) { kids.add(e.target); grew = true } }) }
      setTimeout(() => rf.fitView({ nodes: [...kids].map((id) => ({ id })), padding: 0.25, duration: 500, maxZoom: 1.1 }), 60)
    }
  }, [nodes])

  const expandFeeders = () => {
    if (!tree) return
    setExpanded((s) => { const n = new Set(s); n.add(`ss:${sid}`); tree.feeders.forEach((f) => (f.dtc_count || f.poles_direct.total) && n.add(`f:${f.id}`)); return n }); fitNext.current = true
  }
  const collapseAll = () => { setExpanded(new Set([`ss:${sid}`])); setTrace(null); fitNext.current = true }

  const runTrace = async (dtcId) => {
    try {
      const r = await api.trace(dtcId)
      if (r.error) { setTrace({ dtcId, error: r.message }); return }
      setTrace({ dtcId, ...r, leafAssets: new Set(r.nodes.filter((n) => n.leaf).map((n) => n.asset_id)) })
    } catch (e) { setTrace({ dtcId, error: e.message }) }
  }

  const onNodeClick = (_, n) => { if (n.type !== 'more') setSelected({ id: n.id, type: n.type, data: n.data }) }

  const stats = tree?.summary
  return (
    <div className="diagram">
      <div className="d-bar">
        <div className="d-pick">
          <input placeholder="Search substation by name or code…" value={q} onChange={(e) => setQ(e.target.value)} />
          <select value={sid || ''} onChange={(e) => setSid(Number(e.target.value))}>
            {!sid && <option value="">Select a substation…</option>}
            {subs.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.code}) · {s.feeders}F/{s.dtcs}D</option>)}
            {sid && !subs.some((s) => s.id === sid) && tree && <option value={sid}>{tree.substation.name}</option>}
          </select>
        </div>
        <div className="d-actions">
          <button className="btn sm" onClick={expandFeeders}>Expand feeders</button>
          <button className="btn sm" onClick={collapseAll}>Collapse all</button>
          <button className="btn sm" onClick={() => rf.fitView({ padding: 0.15, duration: 400 })}>Fit view</button>
          <label className="chk"><input type="checkbox" checked={highlight} onChange={(e) => setHighlight(e.target.checked)} /> Highlight problems</label>
        </div>
      </div>

      {stats && (
        <div className="d-stats">
          <span><b>{fmt(stats.feeders)}</b> feeders</span><span><b>{fmt(stats.dtcs)}</b> DTCs</span>
          <span className="ht"><b>{fmt(stats.poles.HT)}</b> HT</span><span className="lt"><b>{fmt(stats.poles.LT)}</b> LT</span>
          <span><b>{fmt(stats.poles.total)}</b> poles</span>
          <span className="good"><b>{fmt(stats.poles_connected)}</b> connected</span>
          <span className="badtxt"><b>{fmt(stats.poles_orphan)}</b> orphan</span>
          {issues && <span className="warntxt"><b>{fmt(issues.dtcs_without_poles.count)}</b> DTCs w/o poles · <b>{fmt(issues.dtcs_without_transformer_asset.count)}</b> w/o transformer asset · <b>{fmt(issues.deleted_connections_touching_substation.count)}</b> deleted connections</span>}
        </div>
      )}

      <div className="d-body">
        <div className="d-canvas">
          {err && <div className="d-msg err">{err}</div>}
          {loading && <div className="d-msg">Loading network from the database…</div>}
          {!sid && !loading && <div className="d-msg">Choose a substation to draw its network.</div>}
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} onNodeClick={onNodeClick} onPaneClick={() => setSelected(null)}
            minZoom={0.03} maxZoom={2} nodesConnectable={false} proOptions={{ hideAttribution: true }} colorMode="dark">
            <Background color="#12304f" gap={22} />
            <Controls />
            <MiniMap pannable zoomable nodeColor={(n) => (n.data?.bad ? '#ef4444' : n.type === 'ss' ? '#1da1f2' : n.type === 'f' ? '#10b981' : n.type === 'd' ? '#8b5cf6' : '#4f6786')} maskColor="rgba(6,15,30,.7)" />
          </ReactFlow>
          <div className="legend">
            <span><i className="lg ss" />Substation</span><span><i className="lg f" />Feeder</span><span><i className="lg d" />DTC</span>
            <span><i className="lg ht" />HT pole</span><span><i className="lg lt" />LT pole</span>
            <span><i className="lg bad" />Orphan / missing</span><span><i className="lg odd" />Disconnected from DTC</span><span><i className="lg warn" />Incomplete data</span>
            <span><i className="lg line" />Connection</span><span><i className="lg del" />Deleted connection</span>
          </div>
        </div>
        <Details sel={selected} tree={tree} trace={trace} onTrace={runTrace} />
      </div>
    </div>
  )
}

/* ----------------------------------------------------------------- details panel */
function Row({ k, v }) { return v === null || v === undefined || v === '' ? null : <div className="kv"><span>{k}</span><b>{typeof v === 'number' ? fmt(v) : String(v)}</b></div> }

function Details({ sel, tree, trace, onTrace }) {
  if (!sel) return <aside className="d-side"><h4>Details</h4><p className="muted">Click any node to see its attributes. Use + / − on a node to expand or collapse that branch. Scroll to zoom, drag to pan.</p></aside>
  const d = sel.data
  const org = tree?.substation
  return (
    <aside className="d-side">
      <h4>{sel.type === 'ss' ? 'Substation' : sel.type === 'f' ? 'Feeder' : sel.type === 'd' ? 'DTC' : sel.type === 'p' ? 'Pole' : 'Pole group'}</h4>
      <div className="d-title">{d.name || d.nin || d.label}</div>
      {sel.type === 'ss' && (<>
        <Row k="Code" v={d.code} /><Row k="Voltage" v={org.voltage_level} /><Row k="Region" v={org.region} /><Row k="Zone" v={org.zone} /><Row k="Circle" v={org.circle} />
        <Row k="Division" v={org.division} /><Row k="Sub-division" v={org.sub_division} /><Row k="BU" v={org.bu} />
        <Row k="Feeders" v={d.feeders} /><Row k="DTCs" v={d.dtcs} /><Row k="Total poles" v={d.poles.total} /><Row k="HT poles" v={d.poles.HT} /><Row k="LT poles" v={d.poles.LT} />
      </>)}
      {sel.type === 'f' && (<>
        <Row k="Code" v={d.code} /><Row k="DTCs" v={d.dtc_count} /><Row k="Total poles" v={d.poles.total} /><Row k="HT poles" v={d.poles.HT} /><Row k="LT poles" v={d.poles.LT} />
        <Row k="Poles directly on feeder" v={d.poles_direct.total} />
        {d.no_dtc && <p className="warntxt">This feeder has no DTC recorded under it.</p>}
      </>)}
      {sel.type === 'd' && (<>
        <Row k="DTC code" v={d.code} /><Row k="NIN" v={d.nin} /><Row k="Status" v={d.status} /><Row k="Transformer asset id" v={d.asset_id} />
        <Row k="Total poles" v={d.poles.total} /><Row k="HT poles" v={d.poles.HT} /><Row k="LT poles" v={d.poles.LT} /><Row k="Orphan poles" v={d.orphan_poles} />
        {d.issues.length > 0 && <p className="warntxt">Issues: {d.issues.map((i) => i.replace(/_/g, ' ')).join(', ')}</p>}
        <button className="btn" onClick={() => onTrace(d.id)}>Trace network to last pole</button>
        {trace && trace.dtcId === d.id && (trace.error ? <p className="badtxt">{trace.error}</p> : (
          <div className="trace">
            <b>Trace from this DTC</b>
            <Row k="Connected assets reached" v={trace.nodes.length} /><Row k="Network depth (hops)" v={trace.max_depth} /><Row k="Last connected poles" v={trace.leaf_count} />
            {trace.truncated && <p className="warntxt">Trace stopped at the safety limit ({trace.nodes.length} nodes) — the connected network is larger.</p>}
            <div className="leafs">{trace.nodes.filter((n) => n.leaf && n.nin).slice(0, 25).map((n) => <div key={n.asset_id}>{n.nin} <small>· {n.depth} hops</small></div>)}</div>
            <p className="muted">Last poles that are currently on screen are outlined in purple.</p>
          </div>
        ))}
      </>)}
      {sel.type === 'p' && (<>
        <Row k="NIN" v={d.nin} /><Row k="Pole number" v={d.pole_no} /><Row k="Type (HT/LT)" v={d.kind} /><Row k="Pole type" v={d.pole_type} /><Row k="Condition" v={d.pole_condition} />
        <Row k="Voltage" v={d.voltage_level} /><Row k="Connections" v={d.active_connections} /><Row k="Status" v={d.status} />
        <Row k="Latitude" v={d.latitude} /><Row k="Longitude" v={d.longitude} />
        {d.status === 'orphan' && <p className="badtxt">Orphan: zero incoming and zero outgoing connections.</p>}
        {d.status === 'disconnected' && <p className="warntxt">Has connections, but not wired to this DTC's transformer.</p>}
        {d.status === 'unverified' && <p className="muted">This DTC has no transformer asset, so connectivity to it cannot be verified.</p>}
      </>)}
      {(sel.type === 'g' || sel.type === 'fg') && <Row k="Poles" v={d.count} />}
    </aside>
  )
}

export default function NetworkDiagram(props) {
  return <ReactFlowProvider><Diagram {...props} /></ReactFlowProvider>
}
