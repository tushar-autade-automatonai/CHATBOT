"""Import GIS reference layers used by the encroachment / proximity analyses into gis_ext (never into network tables).

  # buildings, roads and wooded/green areas from the offline base map (OpenStreetMap, around the network)
  venv/bin/python -m tools.import_gis_layer basemap [--zoom 15] [--replace]

  # a tree inventory: CSV with columns latitude, longitude [, height_m, canopy_m, species, id]
  venv/bin/python -m tools.import_gis_layer trees trees.csv --source "Ward 12 tree survey 2026" [--replace]

  # any GeoJSON: Point features -> trees (--as tree) or features of a kind (--as building|road|boundary|water|vegetation)
  venv/bin/python -m tools.import_gis_layer geojson file.geojson --as boundary --source "BU boundaries" [--name-field NAME]

Imports run in one transaction as the editor role (INSERT/DELETE on gis_ext only)."""
import argparse
import csv
import gzip
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import config, writedb  # noqa: E402

VEG = {"wood", "forest", "nature_reserve", "orchard", "scrub", "park", "garden", "grass", "meadow", "farmland", "village_green", "recreation_ground"}
ROAD = {"highway", "major_road", "minor_road"}            # footpaths and tracks are not roads for proximity checks


def _ins_features(conn, rows):
    from psycopg2.extras import execute_values
    cur = conn.connection.cursor()
    execute_values(cur, "INSERT INTO gis_ext.feature (kind, name, geom, source, source_ref) VALUES %s",
                   rows, template="(%s, %s, ST_MakeValid(ST_SetSRID(ST_GeomFromText(%s), 4326)), %s, %s)", page_size=2000)   # tile-clipped polygons can be invalid at the cut


def _ins_trees(conn, rows):
    from psycopg2.extras import execute_values
    cur = conn.connection.cursor()
    execute_values(cur, "INSERT INTO gis_ext.tree (geom, height_m, canopy_m, species, source, source_ref) VALUES %s",
                   rows, template="(ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s, %s, %s, %s, %s)", page_size=2000)


def _wkt(gt, coords):
    ring = lambda r: "(" + ", ".join(f"{x:.7f} {y:.7f}" for x, y in r) + ")"
    if gt == "Point":
        return f"POINT({coords[0]:.7f} {coords[1]:.7f})"
    if gt == "LineString":
        return "LINESTRING" + ring(coords) if len(coords) >= 2 else None
    if gt == "MultiLineString":
        parts = [ring(c) for c in coords if len(c) >= 2]
        return f"MULTILINESTRING({', '.join(parts)})" if parts else None
    if gt == "Polygon":
        rings = [r for r in coords if len(r) >= 4]
        return f"POLYGON({', '.join(ring(r) for r in rings)})" if rings else None
    if gt == "MultiPolygon":
        polys = ["(" + ", ".join(ring(r) for r in p if len(r) >= 4) + ")" for p in coords if p and len(p[0]) >= 4]
        return f"MULTIPOLYGON({', '.join(polys)})" if polys else None
    return None


def _tile_to_lonlat(z, x, y, extent):
    n = 1 << z

    def f(px, py):
        lon = (x + px / extent) / n * 360 - 180
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n))))
        return lon, lat
    return f


def _map_coords(gt, coords, f):
    if gt == "Point":
        return list(f(*coords))
    if gt in ("LineString",):
        return [f(*p) for p in coords]
    if gt in ("MultiLineString", "Polygon"):
        return [[f(*p) for p in part] for part in coords]
    if gt == "MultiPolygon":
        return [[[f(*p) for p in r] for r in poly] for poly in coords]
    return None


def basemap(args):
    import mapbox_vector_tile
    from pmtiles.reader import MmapSource, Reader, all_tiles
    from pmtiles.tile import zxy_to_tileid  # noqa: F401
    path = Path(config.TILE_DIR) / "basemap.pmtiles"
    if not path.is_file():
        sys.exit("No offline base map: run  venv/bin/python -m tools.extract_basemap  first.")
    rows, n_tiles = [], 0
    with open(path, "rb") as fh:
        get = MmapSource(fh)
        for (z, x, y), data in all_tiles(get):
            if z != args.zoom:
                continue
            n_tiles += 1
            t = mapbox_vector_tile.decode(gzip.decompress(data), default_options={"y_coord_down": True})
            for layer, kind_of in (("buildings", lambda p: "building"),
                                   ("roads", lambda p: "road" if p.get("kind") in ROAD else None),
                                   ("landuse", lambda p: "vegetation" if p.get("kind") in VEG else None),
                                   ("natural", lambda p: "vegetation" if p.get("kind") in VEG else None),
                                   ("water", lambda p: "water" if p.get("kind") in ("water", "lake", "river", "reservoir", "basin") else None)):
                if layer not in t:
                    continue
                f = _tile_to_lonlat(z, x, y, t[layer]["extent"])
                for ft in t[layer]["features"]:
                    kind = kind_of(ft["properties"])
                    if not kind:
                        continue
                    g = ft["geometry"]
                    wkt = _wkt(g["type"], _map_coords(g["type"], g["coordinates"], f))
                    if wkt:
                        p = ft["properties"]
                        rows.append((kind, p.get("name") or p.get("kind_detail") or p.get("kind"), wkt, "OpenStreetMap (offline base map)",
                                     f"z{z}/{x}/{y}"))
    print(f"{n_tiles} tiles at zoom {args.zoom}: {len(rows):,} features")
    with writedb.begin() as conn:
        if args.replace:
            writedb.execute(conn, "DELETE FROM gis_ext.feature WHERE source = 'OpenStreetMap (offline base map)'")
        _ins_features(conn, rows)
    counts = writedb.records("SELECT kind, count(*) AS n FROM gis_ext.feature GROUP BY 1 ORDER BY 1")
    print("Imported. Features now stored:", ", ".join(f"{r['kind']} {r['n']:,}" for r in counts))


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def trees(args):
    rows = []
    with open(args.file, newline="", encoding="utf-8-sig") as fh:
        for i, r in enumerate(csv.DictReader(fh)):
            k = {c.lower().strip(): v for c, v in r.items()}
            lat, lon = _f(k.get("latitude") or k.get("lat")), _f(k.get("longitude") or k.get("lon") or k.get("lng"))
            if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                print(f"  skipped row {i + 2}: no valid latitude/longitude")
                continue
            rows.append((lon, lat, _f(k.get("height_m") or k.get("height")), _f(k.get("canopy_m") or k.get("canopy")),
                         k.get("species") or None, args.source, k.get("id") or str(i + 1)))
    with writedb.begin() as conn:
        if args.replace:
            writedb.execute(conn, "DELETE FROM gis_ext.tree WHERE source = :s", {"s": args.source})
        _ins_trees(conn, rows)
    print(f"Imported {len(rows):,} trees from {args.file}.")


def geojson(args):
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    feats = data["features"] if data.get("type") == "FeatureCollection" else [data]
    trees_rows, feat_rows = [], []
    for i, ft in enumerate(feats):
        g, p = ft.get("geometry") or {}, ft.get("properties") or {}
        if not g:
            continue
        ref = str(ft.get("id") or p.get("id") or i + 1)
        if args.as_kind == "tree":
            if g["type"] != "Point":
                continue
            lon, lat = g["coordinates"][:2]
            trees_rows.append((lon, lat, _f(p.get("height_m") or p.get("height")), _f(p.get("canopy_m")), p.get("species"), args.source, ref))
        else:
            wkt = _wkt(g["type"], g["coordinates"])
            if wkt:
                feat_rows.append((args.as_kind, p.get(args.name_field) if args.name_field else p.get("name"), wkt, args.source, ref))
    with writedb.begin() as conn:
        if args.replace:
            writedb.execute(conn, "DELETE FROM gis_ext.tree WHERE source = :s", {"s": args.source})
            writedb.execute(conn, "DELETE FROM gis_ext.feature WHERE source = :s", {"s": args.source})
        if trees_rows:
            _ins_trees(conn, trees_rows)
        if feat_rows:
            _ins_features(conn, feat_rows)
    print(f"Imported {len(trees_rows):,} trees and {len(feat_rows):,} {args.as_kind} features from {args.file}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("basemap")
    b.add_argument("--zoom", type=int, default=15)
    b.add_argument("--replace", action="store_true")
    t = sub.add_parser("trees")
    t.add_argument("file")
    t.add_argument("--source", required=True)
    t.add_argument("--replace", action="store_true")
    g = sub.add_parser("geojson")
    g.add_argument("file")
    g.add_argument("--as", dest="as_kind", required=True, choices=["tree", "building", "road", "boundary", "water", "vegetation"])
    g.add_argument("--source", required=True)
    g.add_argument("--name-field")
    g.add_argument("--replace", action="store_true")
    a = ap.parse_args()
    {"basemap": basemap, "trees": trees, "geojson": geojson}[a.cmd](a)


if __name__ == "__main__":
    main()
