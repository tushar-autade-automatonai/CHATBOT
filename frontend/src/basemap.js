// Base maps served by our own backend from data/tiles - the browser never calls an internet tile server.
import L from 'leaflet'
import { leafletLayer } from 'protomaps-leaflet'

let status
export const tileStatus = () => (status ||= fetch('/api/tiles/status').then((r) => r.json())
  .catch(() => ({ vector: { available: false }, raster: { available: false } })))

export const defaultBase = (st) => (st?.vector?.available ? 'vector' : st?.raster?.available ? 'raster' : 'blank')

export function makeBase(kind, st) {
  if (kind === 'vector' && st?.vector?.available) {
    return leafletLayer({ url: '/tiles/basemap.pmtiles', flavor: 'dark', lang: 'en', maxDataZoom: st.vector.max_zoom || 15,
      attribution: '&copy; OpenStreetMap contributors · Protomaps (offline extract)' })
  }
  if (kind === 'raster' && st?.raster?.available) {
    return L.tileLayer('/tiles/raster/{z}/{x}/{y}.png', { maxZoom: 20, maxNativeZoom: 19, attribution: 'local raster tiles' })
  }
  return null
}
