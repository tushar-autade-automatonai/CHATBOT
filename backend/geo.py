"""Geographic view of the network: real coordinates from `assets`, real lines from `asset_connections`.

Nothing here joins assets by proximity. A pole without a live connection record is flagged `orphan`
(connection *unknown*), and an endpoint without coordinates is counted but never drawn at an invented position.
"""
from . import db, network as net

MAX_POLES = 8000
_LIVE_POLE = 'p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)'
_HAS_XY = "a.latitude IS NOT NULL AND a.longitude IS NOT NULL AND a.latitude <> 0 AND a.longitude <> 0"


def map_data(substation_id: int | None = None, feeder_id: int | None = None, dtc_id: int | None = None):
    """Map payload for a substation, feeder or DTC (most specific id wins)."""
    if not (substation_id or feeder_id or dtc_id):
        return None
    if dtc_id:
        r = db.records("SELECT sub_station_id, feeder_id FROM distribution_transformer_master WHERE id=:i", {"i": dtc_id})
        if not r:
            return None
        substation_id, feeder_id = r[0]["sub_station_id"], r[0]["feeder_id"]
    elif feeder_id:
        r = db.records("SELECT sub_station_id FROM feeders WHERE id=:i", {"i": feeder_id})
        if not r:
            return None
        substation_id = r[0]["sub_station_id"]
    info = net.substation_info(substation_id)
    if not info:
        return None
    if dtc_id:
        where, sc = "s.dtc_id = :sc", dtc_id
    elif feeder_id:
        # same ownership rule as network.substation_tree(): a DTC's poles belong to the DTC's own feeder
        where, sc = "((s.dtc_id IS NULL AND s.feeder_id = :sc) OR (m.is_delete = 0 AND m.feeder_id = :sc))", feeder_id
    else:
        where, sc = "s.substation_id = :sc", substation_id
    params = {"sc": sc}

    sub = db.records("""
        SELECT a.id AS asset_id, a.nin, a.latitude AS lat, a.longitude AS lon FROM assets a
        WHERE a.asset_type_code = 'SUB_STATION' AND a.nin = :code AND a."isDelete" IS NOT TRUE LIMIT 1""", {"code": info["code"]})
    substation = {**info, **(sub[0] if sub else {}), "has_location": bool(sub and sub[0]["lat"] and sub[0]["lon"])}
    if substation["has_location"]:
        substation["lat"], substation["lon"] = float(substation["lat"]), float(substation["lon"])

    feeders = db.records("""
        SELECT f.id, f.name, f.code,
               (SELECT count(*) FROM distribution_transformer_master m WHERE m.feeder_id = f.id AND m.is_delete = 0) AS dtcs,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND """ + _LIVE_POLE + """
                 LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
                 WHERE ((s.dtc_id IS NULL AND s.feeder_id = f.id) OR (m.is_delete = 0 AND m.feeder_id = f.id)) AND s."isDelete" IS NOT TRUE) AS poles
        FROM feeders f WHERE f.sub_station_id = :ss AND f.is_delete = 0 AND (CAST(:fid AS int) IS NULL OR f.id = :fid)
        ORDER BY f.name""", {"ss": substation_id, "fid": feeder_id})

    dtc_where = "m.id = :sc" if dtc_id else ("m.feeder_id = :sc" if feeder_id else "m.sub_station_id = :sc")
    dtc_rows = db.records(f"""
        SELECT m.id, m.dtc_name AS name, m.dtc_code AS code, m.feeder_id, m.nin FROM distribution_transformer_master m
        WHERE {dtc_where} AND m.is_delete = 0 ORDER BY m.dtc_code""", params, limit=20000)
    assets = net.dt_assets_for([d["id"] for d in dtc_rows]) if dtc_rows else {}
    xy = {}
    if assets:
        for r in db.records(f"SELECT a.id, a.latitude AS lat, a.longitude AS lon FROM assets a WHERE a.id = ANY(:ids) AND {_HAS_XY}",
                            {"ids": list(assets.values())}, limit=20000):
            xy[r["id"]] = r
    dtcs = []
    for d in dtc_rows:
        aid = assets.get(d["id"])
        p = xy.get(aid)
        dtcs.append({**d, "asset_id": aid, "lat": float(p["lat"]) if p else None, "lon": float(p["lon"]) if p else None})

    poles = db.records(f"""
        SELECT a.id AS asset_id, a.nin, p.painted_pole_number AS pole_no, {net.KIND} AS kind, p.pole_type, p.pole_condition,
               p.voltage_level, a.latitude AS lat, a.longitude AS lon, s.dtc_id,
               COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id) AS feeder_id,
               EXISTS (SELECT 1 FROM asset_connections c WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = a.id OR c.to_asset_id = a.id)) AS connected
        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE} JOIN assets a ON a.id = p.asset_id
        LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
        WHERE {where} AND s."isDelete" IS NOT TRUE AND {_HAS_XY}
        ORDER BY a.id LIMIT {MAX_POLES + 1}""", params, limit=MAX_POLES + 1)
    truncated = len(poles) > MAX_POLES
    poles = poles[:MAX_POLES]
    for p in poles:
        p["lat"], p["lon"] = float(p["lat"]), float(p["lon"])
    total_poles = db.scalar(f"""SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE}
                                LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id WHERE {where} AND s."isDelete" IS NOT TRUE""", params)

    ids = [p["asset_id"] for p in poles] + [d["asset_id"] for d in dtcs if d["lat"] is not None]
    if substation["has_location"]:
        ids.append(substation["asset_id"])
    conns, all_conn = [], 0
    if ids:
        all_conn = db.scalar(f"""SELECT count(*) FROM asset_connections c WHERE {net.ACTIVE_CONN}
                                 AND (c.from_asset_id = ANY(:ids) OR c.to_asset_id = ANY(:ids))""", {"ids": ids})
        conns = db.records(f"""
            SELECT c.id, c.from_asset_id AS a, c.to_asset_id AS b FROM asset_connections c
            WHERE {net.ACTIVE_CONN} AND c.from_asset_id = ANY(:ids) AND c.to_asset_id = ANY(:ids)""", {"ids": ids}, limit=40000)
    by_id = {p["asset_id"]: (p["lat"], p["lon"]) for p in poles}
    by_id.update({d["asset_id"]: (d["lat"], d["lon"]) for d in dtcs if d["lat"] is not None})
    if substation["has_location"]:
        by_id[substation["asset_id"]] = (substation["lat"], substation["lon"])
    lines = [{"id": c["id"], "from": c["a"], "to": c["b"], "a": by_id[c["a"]], "b": by_id[c["b"]]}
             for c in conns if c["a"] in by_id and c["b"] in by_id]

    return {
        "scope": "dtc" if dtc_id else "feeder" if feeder_id else "substation",
        "substation": substation, "feeders": feeders, "dtcs": dtcs, "poles": poles, "lines": lines,
        "stats": {
            "poles_total": total_poles, "poles_on_map": len(poles),
            "poles_without_coordinates": None if truncated else total_poles - len(poles),
            "dtcs": len(dtcs), "dtcs_without_coordinates": sum(1 for d in dtcs if d["lat"] is None),
            "connections_drawn": len(lines), "connections_involving_scope": all_conn,
            "connections_not_drawn": max(all_conn - len(lines), 0),
            "orphan_poles": sum(1 for p in poles if not p["connected"]), "truncated": truncated,
            "by_kind": {k: sum(1 for p in poles if p["kind"] == k) for k in ("HT", "LT", "HT+LT", "UNSPECIFIED")},
        },
        "notes": ["Lines are drawn only from live asset_connections records; assets with no record are shown as 'connection unknown'.",
                  "Feeders have no coordinates in the database and are shown as groups, not on the map."],
    }
