"""
Local base maps, so the GIS map works without an internet connection. Nothing here is ever fetched by the browser
from the internet; all map data is served by this backend from the data/tiles folder.

1. Vector base map (recommended):  data/tiles/basemap.pmtiles
   A one-time regional extract of the Protomaps OpenStreetMap basemap, made with tools/download_offline_map.sh.
   Served with HTTP range requests at /tiles/basemap.pmtiles and drawn in the browser by protomaps-leaflet.

2. Raster tiles (optional), layer name "raster":
     data/tiles/raster/{z}/{x}/{y}.png   or   data/tiles/raster.mbtiles
   Use this if you already have raster tiles you are allowed to use offline (e.g. from your own GIS tile server).
   If TILE_UPSTREAM_URL is set AND TILE_ONLINE_FETCH=1, missing tiles are fetched from that server and stored.
   Do not point this at tile.openstreetmap.org: its usage policy forbids caching tiles for offline use (it answers 403).
"""
import logging
import re
import sqlite3
import threading
import time
from pathlib import Path

import httpx

from . import config

log = logging.getLogger("msedcl.tiles")

_NAME = re.compile(r"^[a-z0-9_-]{1,32}$")
_client = None
_lock = threading.Lock()
_offline_until = 0.0            # after a failed fetch, stop trying for a while (no stalls per tile when offline)


def tile_dir() -> Path:
    return Path(config.TILE_DIR)


def pmtiles_path() -> Path:
    return tile_dir() / "basemap.pmtiles"


def _http():
    global _client
    if _client is None:
        _client = httpx.Client(timeout=6.0, headers={"User-Agent": config.TILE_USER_AGENT}, follow_redirects=True)
    return _client


def _from_mbtiles(layer, z, x, y):
    f = tile_dir() / f"{layer}.mbtiles"
    if not f.is_file():
        return None
    con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
    try:
        row = con.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                          (z, x, (1 << z) - 1 - y)).fetchone()          # MBTiles rows are TMS (flipped y)
        return row[0] if row else None
    finally:
        con.close()


def get_tile(layer: str, z: int, x: int, y: int):
    """Raster tile: return (png bytes, source) or (None, reason)."""
    global _offline_until
    if not _NAME.match(layer) or not (0 <= z <= 22) or not (0 <= x < (1 << z)) or not (0 <= y < (1 << z)):
        return None, "invalid"
    path = tile_dir() / layer / str(z) / str(x) / f"{y}.png"
    if path.is_file():
        return path.read_bytes(), "disk"
    data = _from_mbtiles(layer, z, x, y)
    if data:
        return data, "mbtiles"
    if layer != "raster" or not (config.TILE_ONLINE_FETCH and config.TILE_UPSTREAM_URL) or time.time() < _offline_until:
        return None, "missing"
    try:
        r = _http().get(config.TILE_UPSTREAM_URL.format(z=z, x=x, y=y))
    except Exception as e:                       # offline / DNS failure: back off for a minute
        _offline_until = time.time() + 60
        log.info("tile fetch failed (%s) - local tiles only for 60 s", type(e).__name__)
        return None, "offline"
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/"):
        return None, f"upstream {r.status_code}"           # never store error / "blocked" images
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(r.content)
        tmp.replace(path)
    return r.content, "fetched"


def pmtiles_header(path: Path):
    """min/max zoom and bounds from a PMTiles v3 header (first 127 bytes), or None."""
    import struct
    try:
        with open(path, "rb") as f:
            h = f.read(127)
        if len(h) < 127 or h[:7] != b"PMTiles" or h[7] != 3:
            return None
        min_lon, min_lat, max_lon, max_lat = (v / 1e7 for v in struct.unpack_from("<iiii", h, 102))
        return {"min_zoom": h[100], "max_zoom": h[101], "bounds": [min_lon, min_lat, max_lon, max_lat]}
    except OSError:
        return None


def status():
    d = tile_dir()
    pm = pmtiles_path()
    raster_dir = d / "raster"
    raster_n = sum(1 for _ in raster_dir.rglob("*.png")) if raster_dir.is_dir() else 0
    return {
        "vector": {"available": pm.is_file(), "url": "/tiles/basemap.pmtiles" if pm.is_file() else None,
                   "size_mb": round(pm.stat().st_size / 1e6, 1) if pm.is_file() else 0,
                   **((pmtiles_header(pm) or {}) if pm.is_file() else {})},
        "raster": {"available": raster_n > 0 or (d / "raster.mbtiles").is_file() or bool(config.TILE_ONLINE_FETCH and config.TILE_UPSTREAM_URL),
                   "cached_tiles": raster_n, "mbtiles": (d / "raster.mbtiles").is_file(),
                   "online_fetch": bool(config.TILE_ONLINE_FETCH and config.TILE_UPSTREAM_URL)},
        "maplibre_assets": (d / "assets" / "fonts").is_dir() and (d / "assets" / "sprites").is_dir(),
        "dir": str(d),
        "help": "Run tools/download_offline_map.sh once (needs internet) to create data/tiles/basemap.pmtiles and its fonts/sprites.",
    }


_ASSET_TYPES = {".pbf": "application/x-protobuf", ".json": "application/json", ".png": "image/png"}


def asset_path(rel: str):
    """A file under data/tiles/assets (MapLibre fonts / sprites), or None. Never leaves that folder."""
    base = (tile_dir() / "assets").resolve()
    f = (base / rel).resolve()
    if base not in f.parents or not f.is_file() or f.suffix not in _ASSET_TYPES:
        return None, None
    return f, _ASSET_TYPES[f.suffix]
