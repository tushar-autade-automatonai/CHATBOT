"""GIS analysis: tree / building encroachment, road proximity, span and DTC-distance anomalies, overlapping assets,
suspicious GPS positions and GPS correction suggestions.

Every finding is labelled with its basis:
  "database"  - a value recorded in the database by the field survey (e.g. pole_asset.tree_encroachment = true)
  "gis"       - a POTENTIAL risk computed from geometry (distances between recorded positions / imported reference layers)
Lines are the recorded asset_connections drawn between the two recorded asset positions (straight spans)."""
import statistics

from . import config, db, graph, validation
from .edits import haversine_m, in_bbox

SEG = """seg AS MATERIALIZED (
    SELECT c.id, c.from_asset_id AS a, c.to_asset_id AS b, ST_MakeLine(fa.geom, ta.geom) AS g, c.connection_type AS ctype,
           CASE WHEN c.voltage_level ~ '^[0-9.]+$' AND c.voltage_level::numeric >= 1 THEN 'HT'
                WHEN c.voltage_level ~ '^[0-9.]+$' THEN 'LT'
                WHEN fp.pole_category ILIKE 'HT%%' OR tp.pole_category ILIKE 'HT%%' THEN 'HT' ELSE 'LT' END AS cls,
           ST_Length(ST_MakeLine(fa.geom, ta.geom)::geography) AS len_m,
           (fp.id IS NOT NULL AND tp.id IS NOT NULL) AS pole_to_pole, fp.guarding AS fg, tp.guarding AS tg
    FROM asset_connections c JOIN assets fa ON fa.id = c.from_asset_id JOIN assets ta ON ta.id = c.to_asset_id
    LEFT JOIN pole_asset fp ON fp.asset_id = fa.id LEFT JOIN pole_asset tp ON tp.asset_id = ta.id
    WHERE c."isDelete" IS NOT TRUE AND c.from_asset_id = ANY(:ids) AND c.to_asset_id = ANY(:ids)
      AND fa.geom IS NOT NULL AND ta.geom IS NOT NULL AND fa.latitude <> 0 AND ta.latitude <> 0)""".replace("%%", "%")


def _deg(metres):
    """Search radius in degrees for an index pre-filter (generous: 1 degree >= 100 km anywhere in India)."""
    return (float(metres) + 5) / 100000.0


def _ids(kind, sid):
    g = graph.get()
    return g, sorted(graph.scope_nodes(g, kind, sid or 0))


def layer_counts():
    try:
        rows = db.records("SELECT 'tree' AS k, count(*) AS n FROM gis_ext.tree UNION ALL SELECT kind, count(*) FROM gis_ext.feature GROUP BY kind")
        return {r["k"]: r["n"] for r in rows}
    except Exception:
        return None             # migration not applied


def _seg_point(r, g):
    a, b = g.nodes.get(r["a"]), g.nodes.get(r["b"])
    return {"connection_id": r["id"], "from": graph.label(g, r["a"]), "to": graph.label(g, r["b"]), "class": r["cls"],
            "a": [a["lat"], a["lon"]] if a else None, "b": [b["lat"], b["lon"]] if b else None}


def encroachment(kind="all", sid=None, ht_m=None, lt_m=None, limit=500):
    """Trees near HT/LT lines and poles. Database facts from the survey + GIS distances to an imported tree inventory."""
    ht_m = config.TREE_CLEARANCE_HT_M if ht_m is None else float(ht_m)
    lt_m = config.TREE_CLEARANCE_LT_M if lt_m is None else float(lt_m)
    g, ids = _ids(kind, sid)
    survey = []
    if validation.has("pole_asset", "tree_encroachment"):
        extra = [c for c in ("nearby_tree_height", "clearance_from_ground", "clearance_from_building_road", "surveyor_remarks") if validation.has("pole_asset", c)]
        survey = db.records(f"""SELECT a.id AS asset_id, COALESCE(p.nin, a.nin) AS nin, p.pole_category, a.latitude::float8 AS lat, a.longitude::float8 AS lon
                                {''.join(', p.' + c for c in extra)}
                                FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
                                WHERE p.tree_encroachment IS TRUE AND a.id = ANY(:ids) ORDER BY a.id""", {"ids": ids}, limit=100000)
    layers = layer_counts()
    trees_loaded = bool(layers and layers.get("tree"))
    near_lines, near_poles = [], []
    if trees_loaded:
        for r in db.records(f"""WITH {SEG}
            SELECT t.id AS tree_id, t.height_m, t.canopy_m, t.species, ST_Y(t.geom) AS lat, ST_X(t.geom) AS lon, s.id, s.a, s.b, s.cls,
                   ST_Distance(t.geom::geography, s.g::geography) - COALESCE(t.canopy_m, 0) / 2 AS clearance_m
            FROM gis_ext.tree t JOIN seg s ON t.geom && ST_Expand(s.g, :deg) AND ST_DWithin(t.geom::geography, s.g::geography, :mx + COALESCE(t.canopy_m, 0) / 2)
            ORDER BY clearance_m""", {"ids": ids, "mx": max(ht_m, lt_m), "deg": _deg(max(ht_m, lt_m) + 30)}, limit=100000):
            thr = ht_m if r["cls"] == "HT" else lt_m
            if r["clearance_m"] <= thr:
                near_lines.append({**_seg_point(r, g), "tree_id": r["tree_id"], "tree": [r["lat"], r["lon"]], "height_m": r["height_m"],
                                   "species": r["species"], "clearance_m": round(r["clearance_m"], 2), "threshold_m": thr,
                                   "danger": "high" if r["clearance_m"] <= thr / 2 else "medium", "basis": "gis"})
        for r in db.records("""SELECT t.id AS tree_id, t.height_m, ST_Y(t.geom) AS lat, ST_X(t.geom) AS lon, a.id AS asset_id,
                                      ST_Distance(t.geom::geography, a.geom::geography) - COALESCE(t.canopy_m, 0) / 2 AS clearance_m,
                                      p.pole_category
                               FROM gis_ext.tree t JOIN assets a ON a.id = ANY(:ids) AND a.geom IS NOT NULL AND t.geom && ST_Expand(a.geom, :deg)
                                    AND ST_DWithin(t.geom::geography, a.geom::geography, :mx + COALESCE(t.canopy_m, 0) / 2)
                               JOIN pole_asset p ON p.asset_id = a.id ORDER BY clearance_m""", {"ids": ids, "mx": max(ht_m, lt_m), "deg": _deg(max(ht_m, lt_m) + 30)}, limit=100000):
            thr = ht_m if (r["pole_category"] or "").upper().startswith("HT") else lt_m
            if r["clearance_m"] <= thr:
                near_poles.append({**graph.brief(g, r["asset_id"]), "tree_id": r["tree_id"], "tree": [r["lat"], r["lon"]],
                                   "clearance_m": round(r["clearance_m"], 2), "threshold_m": thr, "basis": "gis"})
    # without individual trees: spans that run through mapped wooded / green areas (OpenStreetMap) are potential vegetation risks
    veg = []
    if layers and layers.get("vegetation"):
        for r in db.records(f"""WITH {SEG}
            SELECT DISTINCT ON (s.id) s.id, s.a, s.b, s.cls, f.name AS area, ST_Length(ST_Intersection(s.g, f.geom)::geography) AS inside_m
            FROM seg s JOIN gis_ext.feature f ON f.kind = 'vegetation' AND f.geom && s.g AND ST_Intersects(f.geom, s.g)
            ORDER BY s.id, inside_m DESC""", {"ids": ids}, limit=100000):
            veg.append({**_seg_point(r, g), "area": r["area"], "length_inside_m": round(r["inside_m"] or 0, 1), "basis": "gis"})
    affected_poles = sorted({x["asset_id"] for x in near_poles} | {s["asset_id"] for s in survey})
    return {
        "thresholds": {"ht_m": ht_m, "lt_m": lt_m},
        "tree_inventory": {"loaded": trees_loaded, "trees": (layers or {}).get("tree", 0),
                           "note": None if trees_loaded else "No tree inventory is stored in the database, so line-to-tree distances cannot be "
                                                             "computed. Import one with tools/import_gis_layer.py (CSV or GeoJSON of tree points)."},
        "survey_flagged_poles": {"basis": "database", "count": len(survey), "poles": survey[:limit],
                                 "field": "pole_asset.tree_encroachment = true (recorded by the field survey)"},
        "trees_near_lines": {"basis": "gis", "count": len(near_lines), "items": near_lines[:limit]},
        "trees_near_poles": {"basis": "gis", "count": len(near_poles), "items": near_poles[:limit]},
        "spans_through_vegetation": {"basis": "gis", "count": len(veg), "items": veg[:limit],
                                     "note": "Mapped wooded/green areas (OpenStreetMap) a span passes through: possible tree contact, needs a field check."},
        "affected_poles": len(affected_poles),
        "affected_line_sections": len({x["connection_id"] for x in near_lines}),
    }


def proximity(kind="all", sid=None, building_m=None, road_m=None, limit=300):
    """Building encroachment and road proximity from imported reference layers (gis_ext.feature)."""
    building_m = config.BUILDING_CLEARANCE_M if building_m is None else float(building_m)
    road_m = config.ROAD_PROXIMITY_M if road_m is None else float(road_m)
    g, ids = _ids(kind, sid)
    layers = layer_counts() or {}
    out = {"layers": layers, "thresholds": {"building_m": building_m, "road_m": road_m}}
    if layers.get("building"):
        rows = db.records(f"""WITH {SEG}
            SELECT DISTINCT ON (s.id) s.id, s.a, s.b, s.cls, f.id AS building_id, ST_Distance(f.geom::geography, s.g::geography) AS d
            FROM seg s JOIN gis_ext.feature f ON f.kind = 'building' AND f.geom && ST_Expand(s.g, :deg) AND ST_DWithin(f.geom::geography, s.g::geography, :m)
            ORDER BY s.id, d""", {"ids": ids, "m": building_m, "deg": _deg(building_m)}, limit=100000)
        out["lines_near_buildings"] = {"basis": "gis", "count": len(rows),
                                       "items": [{**_seg_point(r, g), "building_id": r["building_id"], "distance_m": round(r["d"], 2)} for r in rows[:limit]]}
    else:
        out["lines_near_buildings"] = {"basis": "gis", "count": None, "note": "no building layer imported"}
    if layers.get("road"):
        poles = db.records("""SELECT DISTINCT ON (a.id) a.id AS asset_id, f.name AS road, ST_Distance(f.geom::geography, a.geom::geography) AS d
                              FROM assets a JOIN pole_asset p ON p.asset_id = a.id
                              JOIN gis_ext.feature f ON f.kind = 'road' AND f.geom && ST_Expand(a.geom, :deg) AND ST_DWithin(f.geom::geography, a.geom::geography, :m)
                              WHERE a.id = ANY(:ids) ORDER BY a.id, d""", {"ids": ids, "m": road_m, "deg": _deg(road_m)}, limit=100000)
        cross = db.records(f"""WITH {SEG}
            SELECT DISTINCT ON (s.id) s.id, s.a, s.b, s.cls, s.fg, s.tg, f.name AS road
            FROM seg s JOIN gis_ext.feature f ON f.kind = 'road' AND f.geom && s.g AND ST_Intersects(f.geom, s.g)
            WHERE s.cls = 'HT' ORDER BY s.id""", {"ids": ids}, limit=100000)
        unguarded = [r for r in cross if not (r["fg"] or r["tg"])]
        out["poles_on_road"] = {"basis": "gis", "count": len(poles),
                                "items": [{**graph.brief(g, r["asset_id"]), "road": r["road"], "distance_m": round(r["d"], 2)} for r in poles[:limit]]}
        out["ht_road_crossings"] = {"basis": "gis", "count": len(cross), "unguarded": len(unguarded),
                                    "items": [{**_seg_point(r, g), "road": r["road"], "guarding_recorded": bool(r["fg"] or r["tg"])} for r in cross[:limit]],
                                    "note": "Guarding comes from pole_asset.guarding of the two span poles (database); the crossing itself is geometric."}
    else:
        out["poles_on_road"] = {"basis": "gis", "count": None, "note": "no road layer imported"}
    if layers.get("boundary"):
        rows = db.records("""SELECT a.id AS asset_id FROM assets a WHERE a.id = ANY(:ids) AND a.geom IS NOT NULL AND a.latitude <> 0
                             AND NOT EXISTS (SELECT 1 FROM gis_ext.feature f WHERE f.kind = 'boundary' AND ST_Contains(f.geom, a.geom))""",
                          {"ids": ids}, limit=100000)
        out["outside_boundaries"] = {"basis": "gis", "count": len(rows), "items": [graph.brief(g, r["asset_id"]) for r in rows[:limit]]}
    return out


def anomalies(kind="all", sid=None, limit=300):
    """Span lengths, DTC-to-pole distances, overlaps, suspicious positions and correction suggestions."""
    g, ids = _ids(kind, sid)
    long_spans, short_spans = [], []
    for r in db.records(f"WITH {SEG} SELECT id, a, b, cls, len_m, pole_to_pole FROM seg WHERE pole_to_pole ORDER BY len_m DESC",
                        {"ids": ids}, limit=200000):
        mx = config.SPAN_MAX_HT_M if r["cls"] == "HT" else config.SPAN_MAX_LT_M
        if r["len_m"] > mx:
            long_spans.append({**_seg_point(r, g), "length_m": round(r["len_m"], 1), "max_m": mx, "basis": "gis"})
        elif r["len_m"] < config.SPAN_MIN_M:
            short_spans.append({**_seg_point(r, g), "length_m": round(r["len_m"], 2), "min_m": config.SPAN_MIN_M, "basis": "gis"})
    dtc_far = db.records("""
        SELECT a.id AS asset_id, s.dtc_id, ST_Distance(a.geom::geography, t.geom::geography) AS d
        FROM assets a JOIN pole_asset p ON p.asset_id = a.id JOIN sites s ON s.id = a.site_id
        JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0
        JOIN assets t ON t.asset_type_code = 'DISTRIBUTION_TRANSFORMER' AND t."isDelete" IS NOT TRUE AND t.nin = m.nin AND t.geom IS NOT NULL AND t.latitude <> 0
        WHERE a.id = ANY(:ids) AND a.geom IS NOT NULL AND a.latitude <> 0
          AND NOT ST_DWithin(a.geom::geography, t.geom::geography, :m)""", {"ids": ids, "m": config.DTC_POLE_MAX_M}, limit=100000)
    overlaps = db.records("""
        SELECT a.id AS a, b.id AS b, ST_Distance(a.geom::geography, b.geom::geography) AS d
        FROM assets a JOIN assets b ON b.id > a.id AND b.id = ANY(:ids) AND ST_DWithin(a.geom, b.geom, 0.00005)
        WHERE a.id = ANY(:ids) AND a.geom IS NOT NULL AND a.latitude <> 0 AND b."isDelete" IS NOT TRUE
          AND ST_DWithin(a.geom::geography, b.geom::geography, :m)
          AND EXISTS (SELECT 1 FROM pole_asset p WHERE p.asset_id = a.id) AND EXISTS (SELECT 1 FROM pole_asset p WHERE p.asset_id = b.id)""",
                          {"ids": ids, "m": config.OVERLAP_M}, limit=100000)
    # suspicious positions
    pts = [(a, g.nodes[a]) for a in ids if g.nodes[a]["pole_id"] is not None and g.nodes[a]["lat"] is not None]
    by_feeder = {}
    for a, n in pts:
        by_feeder.setdefault(n["feeder_id"], []).append((n["lat"], n["lon"]))
    med = {f: (statistics.median(p[0] for p in v), statistics.median(p[1] for p in v)) for f, v in by_feeder.items() if len(v) >= 5}
    suspicious = []
    for a, n in pts:
        why = []
        if not in_bbox(n["lat"], n["lon"]):
            why.append("outside the service area" + (" (latitude/longitude look swapped)" if in_bbox(n["lon"], n["lat"]) else ""))
        if round(n["lat"], 4) == n["lat"] and round(n["lon"], 4) == n["lon"]:
            why.append("low precision (4 decimals or fewer, ±11 m)")
        m = med.get(n["feeder_id"])
        if m:
            d = haversine_m(n["lat"], n["lon"], m[0], m[1])
            if d > 5000:
                why.append(f"{d / 1000:.1f} km from the middle of its feeder's poles")
        if why:
            suspicious.append({**graph.brief(g, a), "reasons": why, "basis": "gis"})
    flagged = {x["asset_id"] for x in suspicious}
    span_count = {}
    for s in long_spans:
        for end in (s["from"], s["to"]):
            span_count[end] = span_count.get(end, 0) + 1
    long_both = {a for a in ids if g.nodes[a]["pole_id"] is not None and span_count.get(graph.label(g, a), 0) >= 2}
    suggestions = []
    for a in sorted(flagged | long_both):
        n = g.nodes[a]
        nb = [g.nodes[b] for b in g.adj.get(a, ()) if g.nodes[b]["lat"] is not None and b not in flagged and b not in long_both]
        if n["lat"] is not None and not in_bbox(n["lat"], n["lon"]) and in_bbox(n["lon"], n["lat"]):
            suggestions.append({**graph.brief(g, a), "suggested": [n["lon"], n["lat"]], "method": "swap latitude and longitude",
                                "command": f"move pole asset {a} to latitude {n['lon']} longitude {n['lat']}"})
        elif len(nb) >= 2:
            lat = round(sum(x["lat"] for x in nb) / len(nb), 7)
            lon = round(sum(x["lon"] for x in nb) / len(nb), 7)
            d = haversine_m(n["lat"], n["lon"], lat, lon) if n["lat"] is not None else None
            suggestions.append({**graph.brief(g, a), "suggested": [lat, lon], "method": f"midpoint of its {len(nb)} connected neighbours",
                                "moves_m": round(d, 1) if d is not None else None,
                                "command": f"move pole asset {a} to latitude {lat} longitude {lon}"})
    return {
        "thresholds": {"span_max_ht_m": config.SPAN_MAX_HT_M, "span_max_lt_m": config.SPAN_MAX_LT_M, "span_min_m": config.SPAN_MIN_M,
                       "dtc_pole_max_m": config.DTC_POLE_MAX_M, "overlap_m": config.OVERLAP_M},
        "long_spans": {"basis": "gis", "count": len(long_spans), "items": long_spans[:limit]},
        "short_spans": {"basis": "gis", "count": len(short_spans), "items": short_spans[:limit]},
        "dtc_far_poles": {"basis": "gis", "count": len(dtc_far),
                          "items": [{**graph.brief(g, r["asset_id"]), "dtc_id": r["dtc_id"], "distance_m": round(r["d"], 0)} for r in dtc_far[:limit]]},
        "overlapping": {"basis": "gis", "count": len(overlaps),
                        "items": [{"a": graph.brief(g, r["a"]), "b": graph.brief(g, r["b"]), "distance_m": round(r["d"], 2)} for r in overlaps[:limit]]},
        "suspicious_gps": {"basis": "gis", "count": len(suspicious), "items": suspicious[:limit]},
        "gps_suggestions": {"basis": "gis", "count": len(suggestions), "items": suggestions[:limit],
                            "note": "Suggestions are computed from the recorded positions of connected assets. Nothing is changed until you "
                                    "run the move command and confirm the preview."},
    }


def distance(a: int, b: int):
    r = db.records("""SELECT ST_Distance(x.geom::geography, y.geom::geography) AS m, x.nin AS an, y.nin AS bn
                      FROM assets x, assets y WHERE x.id = :a AND y.id = :b AND x.geom IS NOT NULL AND y.geom IS NOT NULL""", {"a": a, "b": b})
    if not r:
        return None
    g = graph.get()
    path = None
    if a in g.nodes and b in g.nodes:
        seen, parent = graph._bfs(g, a)
        if b in seen:
            p, x = [], b
            while x is not None:
                p.append(x)
                x = parent[x]
            length = sum(haversine_m(g.nodes[p[i]]["lat"], g.nodes[p[i]]["lon"], g.nodes[p[i + 1]]["lat"], g.nodes[p[i + 1]]["lon"])
                         for i in range(len(p) - 1) if g.nodes[p[i]]["lat"] is not None and g.nodes[p[i + 1]]["lat"] is not None)
            path = {"hops": len(p) - 1, "length_m": round(length, 1)}
    return {"a": a, "b": b, "a_nin": r[0]["an"], "b_nin": r[0]["bn"], "straight_m": round(r[0]["m"], 2), "along_network": path}
