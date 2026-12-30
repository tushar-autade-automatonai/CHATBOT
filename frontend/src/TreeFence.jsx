import React, { useEffect, useMemo, useState } from 'react'
import L from 'leaflet'
import { validFence, insideFence } from './fence.js'

export default function TreeFence({ map, survey, markers, onPick }) {
  const [points, setPoints] = useState([])
  const [drawing, setDrawing] = useState(false)
  const project = (ll) => {
    const { x, y } = map.project(ll, 18)
    return [x, y]
  }
  const polygon = useMemo(() => points.map(project), [map, points])
  const valid = useMemo(() => validFence(polygon), [polygon])
  const hits = useMemo(() => !valid || drawing ? [] :
    markers.filter(p => insideFence(polygon, project(p.ll))), [polygon, markers, drawing, valid])

  useEffect(() => {
    if (!drawing) return
    const el = map.getContainer()
    const cursor = el.style.cursor
    el.style.cursor = 'crosshair'
    map.closePopup()
    const add = e => {
      if (e.target.closest('.leaflet-control')) return
      e.stopPropagation()
      const ll = map.mouseEventToLatLng(e)
      setPoints(prev => [...prev, [ll.lat, ll.lng]])
    }
    el.addEventListener('click', add, true)
    return () => {
      el.removeEventListener('click', add, true)
      el.style.cursor = cursor
    }
  }, [drawing, map])

  useEffect(() => {
    const layer = L.layerGroup().addTo(map)
    const opts = { interactive: false, color: '#fbbf24', weight: 3, pane: 'gSel' }
    if (points.length) {
      L.polygon(points, { ...opts, dashArray: drawing ? '6 5' : null, fillOpacity: 0.09 }).addTo(layer)
      if (drawing) for (const ll of points) L.circleMarker(ll, { ...opts, radius: 4 }).addTo(layer)
      for (const p of hits) L.circleMarker(p.ll, { ...opts, radius: 13, fill: false }).addTo(layer)
    }
    return () => layer.remove()
  }, [map, points, hits, drawing])

  function download() {
    const ring = [...points, points[0]].map(([lat, lon]) => [lon, lat])
    const feature = { type: 'Feature', properties: { survey_asset_ids: hits.map(p => p.asset_id) },
      geometry: { type: 'Polygon', coordinates: [ring] } }
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([JSON.stringify(feature)], { type: 'application/geo+json' }))
    a.download = 'tree-encroachment.geojson'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }

  return <div className="gl-note">
    <b>Tree geofence</b>
    {drawing && <div>Click the map to add corners ({points.length}). {points.length < 3 ? 'Add at least three.' : !valid ? 'Avoid crossing edges or repeated points.' : 'Finish to count flagged poles.'}</div>}
    {!drawing && valid && <>
      <div>{hits.length} of {markers.length} mapped survey poles inside or on the boundary.</div>
      <div style={{ maxHeight: 100, overflow: 'auto' }}>{hits.map(p =>
        <div key={p.asset_id}><button className="btn sm" onClick={() => onPick(p.asset_id)}>#{p.asset_id} {p.nin}</button></div>)}</div>
    </>}
    {markers.length < survey.count && <div>Using {markers.length} of {survey.count} flagged poles. Hidden, unmapped or truncated results are excluded.</div>}
    <div className="ap-row" style={{ flexWrap: 'wrap' }}>
      {drawing ? <>
        <button className="btn sm" disabled={!points.length} onClick={() => setPoints(points.slice(0, -1))}>Undo point</button>
        <button className="btn sm" disabled={!valid} onClick={() => setDrawing(false)}>Finish</button>
      </> : <button className="btn sm" onClick={() => setDrawing(true)}>{valid ? 'Edit' : 'Draw geofence'}</button>}
      {(drawing || valid) && <button className="btn sm" onClick={() => { setDrawing(false); setPoints([]) }}>Clear</button>}
      {!drawing && valid && <button className="btn sm" onClick={download}>GeoJSON</button>}
    </div>
  </div>
}
