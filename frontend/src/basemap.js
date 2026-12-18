// Base maps served by our own backend from data/tiles - the browser never calls an internet tile server.
// "Streets" is a MapLibre GL vector map (OpenStreetMap data, Protomaps schema) drawn UNDER the network layers:
// tiles from /tiles/basemap.pmtiles (HTTP range requests), fonts and sprites from /tiles/assets.
import L from 'leaflet'
import maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import '@maplibre/maplibre-gl-leaflet'
import { Protocol } from 'pmtiles'
import { layers, namedFlavor } from '@protomaps/basemaps'

let status
export const tileStatus = () => (status ||= fetch('/api/tiles/status').then((r) => r.json())
  .catch(() => ({ vector: { available: false }, raster: { available: false } })))

export const defaultBase = (st) => (st?.vector?.available ? 'streets' : st?.raster?.available ? 'raster' : 'blank')

let protocolAdded = false
function ensureProtocol() {
  if (protocolAdded) return
  const p = new Protocol()
  maplibregl.addProtocol('pmtiles', p.tile)
  protocolAdded = true
}

export function styleFor(flavor = 'dark', st) {
  const url = `pmtiles://${location.origin}/tiles/basemap.pmtiles`
  const assets = st?.maplibre_assets
  return {
    version: 8,
    ...(assets ? { glyphs: `${location.origin}/tiles/assets/fonts/{fontstack}/{range}.pbf`, sprite: `${location.origin}/tiles/assets/sprites/v4/${flavor}` } : {}),
    sources: {
      protomaps: { type: 'vector', url, attribution: '&copy; <a href="https://openstreetmap.org/copyright">OpenStreetMap</a> contributors · Protomaps (offline extract)' },
    },
    // without the offline fonts, drop label layers instead of fetching fonts from the internet
    layers: layers('protomaps', namedFlavor(flavor), { lang: 'en' }).filter((l) => assets || l.type !== 'symbol'),
  }
}

export function makeBase(kind, st) {
  if ((kind === 'streets' || kind === 'light') && st?.vector?.available) {
    ensureProtocol()
    return L.maplibreGL({ style: styleFor(kind === 'light' ? 'light' : 'dark', st), interactive: false, attributionControl: false,
      maxZoom: 22 })
  }
  if (kind === 'raster' && st?.raster?.available) {
    return L.tileLayer('/tiles/raster/{z}/{x}/{y}.png', { maxZoom: 20, maxNativeZoom: 19, attribution: 'local raster tiles' })
  }
  return null
}
