"""ONE-TIME, needs internet: build data/tiles/basemap.pmtiles (OpenStreetMap vector tiles, Protomaps schema) for offline use.

Pure Python (no Go binary needed). Reads only the tiles it needs from the public Protomaps daily build with HTTP range
requests, merging neighbouring byte ranges:
  * the whole service area (default Maharashtra) up to OVERVIEW_ZOOM (default 12, roads and towns)
  * street level (DETAIL_ZOOM, default 15: buildings, every road) around every substation that has network data,
    computed from the database (pole extent + 2 km), plus any --detail-bbox you pass.

    venv/bin/python -m tools.extract_basemap                 # uses .env for the database
    venv/bin/python -m tools.extract_basemap --detail-zoom 16 --detail-bbox 75.2,19.8,75.4,19.95

Data (c) OpenStreetMap contributors, ODbL - keep the attribution shown on the map.
"""
import argparse
import gzip
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import httpx
from pmtiles.tile import Compression, deserialize_directory, deserialize_header, find_tile, zxy_to_tileid
from pmtiles.writer import Writer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

UA = {"User-Agent": "msedcl-gis-offline-extract/1.0"}
client = httpx.Client(timeout=60, headers=UA, follow_redirects=True, http2=False)


def latest_build():
    r = client.get("https://build-metadata.protomaps.dev/builds.json")
    r.raise_for_status()
    return "https://build.protomaps.com/" + r.json()[-1]["key"]


def fetch(url, off, length, tries=5):
    for i in range(tries):
        try:
            r = client.get(url, headers={"Range": f"bytes={off}-{off + length - 1}"})
            if r.status_code == 206 and len(r.content) == length:
                return r.content
            raise IOError(f"HTTP {r.status_code}, {len(r.content)} bytes")
        except (httpx.HTTPError, IOError) as e:
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def lon2x(lon, z):
    return int((lon + 180) / 360 * (1 << z))


def lat2y(lat, z):
    lat = max(min(lat, 85.0511), -85.0511)
    r = math.radians(lat)
    return int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * (1 << z))


def tiles_in(bbox, z):
    w, s, e, n = bbox
    x0, x1 = lon2x(w, z), lon2x(e, z)
    y0, y1 = lat2y(n, z), lat2y(s, z)
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            yield z, x, y


def detail_boxes_from_db(margin_km=2.0):
    from backend import db
    rows = db.records("""
        SELECT s.substation_id AS sid, min(a.longitude)::float8 AS w, min(a.latitude)::float8 AS s, max(a.longitude)::float8 AS e, max(a.latitude)::float8 AS n
        FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE JOIN sites s ON s.id = p.site_id
        WHERE a.latitude BETWEEN 15 AND 23 AND a.longitude BETWEEN 72 AND 81 GROUP BY 1""")
    rows += db.records("""
        SELECT ss.id AS sid, a.longitude::float8 AS w, a.latitude::float8 AS s, a.longitude::float8 AS e, a.latitude::float8 AS n
        FROM sub_stations ss JOIN assets a ON a.nin = ss.code AND a.asset_type_code = 'SUB_STATION' AND a."isDelete" IS NOT TRUE
        WHERE ss.is_delete = 0 AND a.latitude BETWEEN 15 AND 23 AND (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0))""")
    out = []
    for r in rows:
        dlat = margin_km / 111.0
        dlon = margin_km / (111.0 * math.cos(math.radians((r["s"] + r["n"]) / 2)))
        out.append((r["w"] - dlon, r["s"] - dlat, r["e"] + dlon, r["n"] + dlat))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=os.getenv("BASEMAP_SOURCE") or None, help="pmtiles URL (default: latest Protomaps daily build)")
    ap.add_argument("--bbox", default=os.getenv("BBOX", "72.6,15.6,80.9,22.1"), help="overview area min_lon,min_lat,max_lon,max_lat")
    ap.add_argument("--overview-zoom", type=int, default=int(os.getenv("OVERVIEW_ZOOM", "12")))
    ap.add_argument("--detail-zoom", type=int, default=int(os.getenv("DETAIL_ZOOM", "15")))
    ap.add_argument("--detail-bbox", action="append", default=[], help="extra street-level area(s)")
    ap.add_argument("--no-db", action="store_true", help="do not read substation areas from the database")
    ap.add_argument("--out", default=os.path.join(os.getenv("TILE_DIR", str(ROOT / "data" / "tiles")), "basemap.pmtiles"))
    ap.add_argument("--threads", type=int, default=8)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()

    src = a.source or latest_build()
    head = fetch(src, 0, 16384)
    h = deserialize_header(head[:127])
    print(f"Source: {src}  (max zoom {h['max_zoom']}, tile compression {h['tile_compression']})")

    @lru_cache(maxsize=4096)
    def directory(off, length):
        raw = fetch(src, off, length) if off + length > len(head) else head[off:off + length]
        return deserialize_directory(raw)          # decompresses (gzip) itself

    def locate(tid):
        off, ln = h["root_offset"], h["root_length"]
        for _ in range(4):
            e = find_tile(directory(off, ln), tid)
            if e is None:
                return None
            if e.run_length == 0:
                off, ln = h["leaf_directory_offset"] + e.offset, e.length
            else:
                return h["tile_data_offset"] + e.offset, e.length
        return None

    overview = tuple(float(x) for x in a.bbox.split(","))
    detail = [tuple(float(x) for x in b.split(",")) for b in a.detail_bbox]
    if not a.no_db:
        try:
            detail += detail_boxes_from_db()
        except Exception as e:
            print(f"(could not read substation areas from the database: {str(e).splitlines()[0]})")
    want = set()
    for z in range(0, a.overview_zoom + 1):
        want.update(zxy_to_tileid(*t) for t in tiles_in(overview, z))
    for b in detail:
        for z in range(a.overview_zoom + 1, a.detail_zoom + 1):
            want.update(zxy_to_tileid(*t) for t in tiles_in(b, z))
    print(f"{len(want):,} tiles requested ({len(detail)} street-level areas). Resolving directories…")
    t0 = time.time()
    with ThreadPoolExecutor(a.threads) as ex:
        locs = dict(zip(sorted(want), ex.map(locate, sorted(want))))
    entries = sorted(((tid, loc) for tid, loc in locs.items() if loc), key=lambda x: x[1][0])
    total = sum(ln for off, ln in {loc for _, loc in entries})
    # merge neighbouring byte ranges (gap < 256 KB, chunk < 8 MB)
    ranges, cur = [], None
    for tid, (off, ln) in entries:
        if cur and off - (cur[0] + cur[1]) < 262144 and (off + ln) - cur[0] < 8 << 20:
            cur[1] = max(cur[1], off + ln - cur[0])
            cur[2].append((tid, off, ln))
        else:
            cur = [off, ln, [(tid, off, ln)]]
            ranges.append(cur)
    dl = sum(r[1] for r in ranges)
    print(f"{len(entries):,} tiles exist, {total / 1e6:.1f} MB of tile data in {len(ranges):,} requests ({dl / 1e6:.1f} MB to download).")
    if not a.yes and input("Download? [y/N] ").strip().lower() != "y":
        print("Cancelled.")
        return
    tiles = {}
    done = [0, 0]

    def grab(r):
        buf = fetch(src, r[0], r[1])
        for tid, off, ln in r[2]:
            tiles[tid] = buf[off - r[0]: off - r[0] + ln]
        done[0] += 1
        done[1] += r[1]
        if done[0] % 50 == 0 or done[0] == len(ranges):
            print(f"  {done[0]}/{len(ranges)} requests, {done[1] / 1e6:.1f} MB", flush=True)

    with ThreadPoolExecutor(a.threads) as ex:
        list(ex.map(grab, ranges))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(".pmtiles.part")
    meta_raw = fetch(src, h["metadata_offset"], h["metadata_length"])
    meta = json.loads(gzip.decompress(meta_raw) if h["internal_compression"] == Compression.GZIP else meta_raw)
    meta["msedcl_extract"] = {"source": src, "overview_bbox": overview, "overview_zoom": a.overview_zoom, "detail_zoom": a.detail_zoom,
                              "detail_areas": len(detail), "created": time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(part, "wb") as f:
        w = Writer(f)
        for tid in sorted(tiles):
            w.write_tile(tid, tiles[tid])
        w.finalize({"tile_type": h["tile_type"], "tile_compression": h["tile_compression"], "min_zoom": 0, "max_zoom": a.detail_zoom,
                    "min_lon_e7": int(overview[0] * 1e7), "min_lat_e7": int(overview[1] * 1e7), "max_lon_e7": int(overview[2] * 1e7),
                    "max_lat_e7": int(overview[3] * 1e7), "center_zoom": 7,
                    "center_lon_e7": int((overview[0] + overview[2]) / 2 * 1e7), "center_lat_e7": int((overview[1] + overview[3]) / 2 * 1e7)}, meta)
    part.replace(out)
    print(f"Done in {time.time() - t0:.0f}s: {out} ({out.stat().st_size / 1e6:.1f} MB, {len(tiles):,} tiles).")


if __name__ == "__main__":
    main()
