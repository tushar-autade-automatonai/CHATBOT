"""Geographic view of the network: real coordinates from `assets`, real lines from `asset_connections`.

Nothing here joins assets by proximity. A pole without a live connection record is flagged `orphan`
(connection *unknown*), and an endpoint without coordinates is counted but never drawn at an invented position.
"""
from . import db, network as net

MAX_POLES = 8000
_LIVE_POLE = 'p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)'
_HAS_XY = "a.latitude IS NOT NULL AND a.longitude IS NOT NULL AND a.latitude <> 0 AND a.longitude <> 0"


@net.memo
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
    conns, all_conn, equipment = [], 0, []
    if ids:
        # other recorded equipment (feeder pillars, RMUs, switches, transformers…) reached through live connections
        # from the scope's poles/DTCs/substation, followed through equipment only, so cable runs are drawn end to end
        equipment = _equipment_near(ids, where, params)
        ids = ids + [e["asset_id"] for e in equipment]
        all_conn = db.scalar(f"""SELECT count(*) FROM asset_connections c WHERE {net.ACTIVE_CONN}
                                 AND (c.from_asset_id = ANY(:ids) OR c.to_asset_id = ANY(:ids))""", {"ids": ids})
        conns = db.records(f"""
            SELECT c.id, c.from_asset_id AS a, c.to_asset_id AS b, c.connection_type AS ctype, c.voltage_level AS kv,
                   cb.cable_type, cb.cable_size, cb.number_of_core AS cores, cb.section_length, cb.insulation_type
            FROM asset_connections c LEFT JOIN cable cb ON cb.id = c.cable_master_id
            WHERE {net.ACTIVE_CONN} AND c.from_asset_id = ANY(:ids) AND c.to_asset_id = ANY(:ids)""", {"ids": ids}, limit=40000)
    by_id = {p["asset_id"]: (p["lat"], p["lon"]) for p in poles}
    by_id.update({e["asset_id"]: (e["lat"], e["lon"]) for e in equipment})
    by_id.update({d["asset_id"]: (d["lat"], d["lon"]) for d in dtcs if d["lat"] is not None})
    if substation["has_location"]:
        by_id[substation["asset_id"]] = (substation["lat"], substation["lon"])
    # line class from its recorded endpoints: HT side = HT / HT+LT poles, the substation and the DTC's HV terminal (HT pole -> DTC)
    kind_of = {p["asset_id"]: p["kind"] for p in poles}
    feeder_of = {p["asset_id"]: p["feeder_id"] for p in poles}
    dtc_assets = {d["asset_id"] for d in dtcs if d["lat"] is not None}
    feeder_of.update({d["asset_id"]: d["feeder_id"] for d in dtcs if d["lat"] is not None})

    def line_kind(a, b):
        ka, kb = kind_of.get(a), kind_of.get(b)
        ht_a, ht_b = ka in ("HT", "HT+LT"), kb in ("HT", "HT+LT")
        if (a in dtc_assets and ht_b) or (b in dtc_assets and ht_a):
            return "HT"                                   # HT pole -> DTC tap
        if a in dtc_assets or b in dtc_assets:
            return "LT"                                   # DTC -> LT pole
        if ka == "HT" or kb == "HT" or (ht_a and ht_b):
            return "HT"
        if ka is None and kb is None:
            return "other"
        return "LT"
    lines = [{"id": c["id"], "from": c["a"], "to": c["b"], "a": by_id[c["a"]], "b": by_id[c["b"]], "kind": line_kind(c["a"], c["b"]),
              "feeder_id": feeder_of.get(c["a"]) or feeder_of.get(c["b"]),
              "underground": _is_ug(c["ctype"]), "type": c["ctype"], "kv": c["kv"] or None,
              "cable": {k: c[k] for k in ("cable_type", "cable_size", "cores", "section_length", "insulation_type") if c[k] not in (None, "")} or None}
             for c in conns if c["a"] in by_id and c["b"] in by_id]
    for ln in lines:                                       # equipment-only links: class by recorded voltage
        if ln["kind"] == "other" and ln["cable"] and ln["cable"].get("cable_type") in ("HT", "LT"):
            ln["kind"] = ln["cable"]["cable_type"]
        elif ln["kind"] == "other" and ln["kv"]:
            try:
                ln["kind"] = "HT" if float(ln["kv"]) >= 1 else "LT"
            except ValueError:
                pass
    eq_feeder = {}
    for ln in lines:                                       # equipment inherits the feeder of a pole/DTC it is wired to
        for x, y in ((ln["from"], ln["to"]), (ln["to"], ln["from"])):
            if x not in feeder_of and feeder_of.get(y):
                eq_feeder.setdefault(x, feeder_of[y])
    for e in equipment:
        e["feeder_id"] = eq_feeder.get(e["asset_id"])
    for ln in lines:
        ln["feeder_id"] = ln["feeder_id"] or eq_feeder.get(ln["from"]) or eq_feeder.get(ln["to"])
    fed = {}
    for ln in lines:                                       # HT pole(s) recorded as feeding each DTC
        if ln["from"] in dtc_assets and kind_of.get(ln["to"]) in ("HT", "HT+LT"):
            dt, pole = ln["from"], ln["to"]
        elif ln["to"] in dtc_assets and kind_of.get(ln["from"]) in ("HT", "HT+LT"):
            dt, pole = ln["to"], ln["from"]
        else:
            continue
        if pole not in fed.setdefault(dt, []):            # the same pair can have several connection records
            fed[dt].append(pole)
    for d in dtcs:
        d["fed_by"] = fed.get(d["asset_id"], [])

    return {
        "scope": "dtc" if dtc_id else "feeder" if feeder_id else "substation",
        "substation": substation, "feeders": feeders, "dtcs": dtcs, "poles": poles, "lines": lines, "equipment": equipment,
        "stats": {
            "poles_total": total_poles, "poles_on_map": len(poles),
            "poles_without_coordinates": None if truncated else total_poles - len(poles),
            "dtcs": len(dtcs), "dtcs_without_coordinates": sum(1 for d in dtcs if d["lat"] is None),
            "connections_drawn": len(lines), "connections_involving_scope": all_conn,
            "connections_not_drawn": max(all_conn - len(lines), 0),
            "underground_drawn": sum(1 for ln in lines if ln["underground"]),
            "overhead_drawn": sum(1 for ln in lines if not ln["underground"]),
            "equipment_on_map": len(equipment),
            "orphan_poles": sum(1 for p in poles if not p["connected"]), "truncated": truncated,
            "by_kind": {k: sum(1 for p in poles if p["kind"] == k) for k in ("HT", "LT", "HT+LT", "UNSPECIFIED")},
        },
        "notes": ["Lines are drawn only from live asset_connections records; assets with no record are shown as 'connection unknown'.",
                  "Underground = asset_connections.connection_type 'Underground' or 'Underground Service Cable' (cable details from the cable table when linked).",
                  "Feeders have no coordinates in the database and are shown as groups, not on the map."],
    }


# ------------------------------------------------------------------ overview layer and search
@net.memo
def _is_ug(ctype) -> bool:
    return bool(ctype) and ctype.strip().lower().startswith("underground")


_EQUIP_NAME = {"POLE": "Cable route point", "FEEDER_PILLAR": "Feeder pillar", "RMU": "RMU", "SWITCH": "Switch", "POWER_TRANSFORMER": "Power transformer",
               "BUSBAR": "Busbar", "INCOMING_FEEDER": "Incoming feeder", "DISTRIBUTION_TRANSFORMER": "Distribution transformer"}


_EQUIP_OK = f"""a."isDelete" IS NOT TRUE AND {_HAS_XY} AND a.asset_type_code <> 'SUB_STATION'
                AND (a.asset_type_code <> 'POLE' OR (a.is_dummy IS TRUE AND NOT EXISTS (SELECT 1 FROM pole_asset p WHERE p.asset_id = a.id)))"""


def _equipment_near(seed_ids, scope_where: str, params: dict, hops: int = 4, cap: int = 3000):
    """Located equipment the scope's recorded wiring runs through: pillars, RMUs, switches, transformers and
    cable route points (dummy POLE assets with no pole record). Seeds are the scope's own poles/DTCs/substation plus
    equipment on the scope's sites that has a live connection; links are then followed through equipment only."""
    seen, out = set(seed_ids), []
    own = db.records(f"""
        SELECT DISTINCT a.id AS asset_id, a.nin, a.asset_type_code AS type_code, a.latitude AS lat, a.longitude AS lon
        FROM assets a JOIN sites s ON s.id = a.site_id LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
        WHERE {scope_where} AND s."isDelete" IS NOT TRUE AND {_EQUIP_OK}
          AND EXISTS (SELECT 1 FROM asset_connections c WHERE {net.ACTIVE_CONN} AND a.id IN (c.from_asset_id, c.to_asset_id))""",
                     params, limit=cap)
    frontier = list(seed_ids)
    for r in own:
        if r["asset_id"] not in seen:
            seen.add(r["asset_id"]); frontier.append(r["asset_id"]); out.append(_equip(r))
    for _ in range(hops):
        if not frontier or len(out) >= cap:
            break
        rows = db.records(f"""
            SELECT DISTINCT a.id AS asset_id, a.nin, a.asset_type_code AS type_code, a.latitude AS lat, a.longitude AS lon
            FROM asset_connections c
            JOIN assets a ON a.id = CASE WHEN c.from_asset_id = ANY(:f) THEN c.to_asset_id ELSE c.from_asset_id END
            WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = ANY(:f) OR c.to_asset_id = ANY(:f))
              AND {_EQUIP_OK}""",
                          {"f": frontier}, limit=cap)
        frontier = []
        for r in rows:
            if r["asset_id"] in seen:
                continue
            seen.add(r["asset_id"])
            frontier.append(r["asset_id"])
            out.append(_equip(r))
    return out[:cap]


def _equip(r):
    return {**r, "lat": float(r["lat"]), "lon": float(r["lon"]),
            "type": _EQUIP_NAME.get(r["type_code"], (r["type_code"] or "Equipment").replace("_", " ").title())}


def substation_points():
    """Every live substation that has a located SUB_STATION asset (matched on nin = code), for the overview layer."""
    rows = db.records("""
        SELECT DISTINCT ON (ss.id) ss.id, ss.name, ss.code, ss.voltage_level, a.latitude AS lat, a.longitude AS lon,
               (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0)
                OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0)) AS has_network
        FROM sub_stations ss JOIN assets a ON a.nin = ss.code AND a.asset_type_code = 'SUB_STATION' AND a."isDelete" IS NOT TRUE
        WHERE ss.is_delete = 0 AND """ + _HAS_XY + """ AND a.latitude BETWEEN -90 AND 90 AND a.longitude BETWEEN -180 AND 180
        ORDER BY ss.id, a.id DESC""", limit=200000)
    for r in rows:
        r["lat"], r["lon"] = float(r["lat"]), float(r["lon"])
    total = db.scalar("SELECT count(*) FROM sub_stations WHERE is_delete = 0")
    return {"substations": rows, "total": total, "without_coordinates": total - len(rows)}


def search(q: str, limit: int = 8):
    """Search substations, feeders, DTCs and poles by name / code / NIN / pole number. Each hit says where it sits in the hierarchy."""
    q = (q or "").strip()
    if len(q) < 2:
        return []
    like, pre = f"%{q}%", f"{q}%"
    out = []
    for r in db.records("""SELECT ss.id, ss.name, ss.code FROM sub_stations ss WHERE ss.is_delete = 0 AND (ss.name ILIKE :l OR ss.code ILIKE :p)
                           ORDER BY (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0)) DESC, ss.name LIMIT :n""",
                        {"l": like, "p": pre, "n": limit}):
        out.append({"type": "substation", "id": r["id"], "label": r["name"], "sub": f"Substation · code {r['code']}", "substation_id": r["id"]})
    for r in db.records("""SELECT f.id, f.name, f.code, f.sub_station_id, ss.name AS ss FROM feeders f LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id
                           WHERE f.is_delete = 0 AND (f.name ILIKE :l OR f.code ILIKE :p) ORDER BY f.name LIMIT :n""", {"l": like, "p": pre, "n": limit}):
        out.append({"type": "feeder", "id": r["id"], "label": r["name"], "sub": f"Feeder · {r['ss'] or 'no substation'}",
                    "substation_id": r["sub_station_id"], "feeder_id": r["id"]})
    for r in db.records("""SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, m.sub_station_id, m.feeder_id, f.name AS feeder
                           FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id
                           WHERE m.is_delete = 0 AND (m.dtc_name ILIKE :l OR m.display_name ILIKE :l OR m.dtc_code ILIKE :p OR m.nin ILIKE :p)
                           ORDER BY m.dtc_name LIMIT :n""", {"l": like, "p": pre, "n": limit}):
        out.append({"type": "dtc", "id": r["id"], "label": r["name"], "sub": f"DTC {r['code']} · {r['feeder'] or 'no feeder'}",
                    "substation_id": r["sub_station_id"], "feeder_id": r["feeder_id"], "dtc_id": r["id"]})
    for r in db.records(f"""SELECT p.asset_id, p.nin, p.painted_pole_number AS pole_no, {net.KIND} AS kind, s.substation_id, s.dtc_id,
                                   COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id) AS feeder_id, a.latitude AS lat, a.longitude AS lon
                            FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
                            JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
                            WHERE p.nin ILIKE :l OR p.painted_pole_number ILIKE :p OR p.pole_number_id ILIKE :l OR p.pole_number = :q
                               OR a.id::text = :q
                            ORDER BY (a.id::text = :q) DESC, p.nin LIMIT :n""", {"l": like, "p": pre, "q": q, "n": limit}):
        out.append({"type": "pole", "id": r["asset_id"], "label": r["nin"] or r["pole_no"], "sub": f"{r['kind']} pole · asset {r['asset_id']}" + (f" · no. {r['pole_no']}" if r["pole_no"] else ""),
                    "substation_id": r["substation_id"], "feeder_id": r["feeder_id"], "dtc_id": r["dtc_id"],
                    "lat": float(r["lat"]) if r["lat"] is not None else None, "lon": float(r["lon"]) if r["lon"] is not None else None})
    return out
