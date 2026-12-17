"""
Substation -> Feeder -> HT Pole -> DTC -> LT Pole, built from the live database.

How each link is established (verified against msedcl_poles_v1, nothing inferred from distance):
  Substation -> Feeder   feeders.sub_station_id
  Feeder     -> HT pole  HT / HT+LT poles whose site is on the feeder and not assigned to a DTC (the 11 kV feeder line)
  HT pole    -> DTC      a live asset_connections row between the HT pole and the DTC's transformer asset
  DTC        -> LT pole  pole_asset.site_id -> sites.dtc_id (assignment); kind from pole_category
Poles that fit none of these (e.g. LT poles on a feeder with no DTC) are reported in their own bucket, never re-assigned.
"""
from . import db, network as net

LIVE_POLE = 'p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)'
# a pole belongs to the DTC's feeder when it has a DTC, otherwise to its site's feeder (same rule as network.substation_tree)
OWNER_FEEDER = "COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id)"
HT_KINDS = ("HT", "HT+LT")


def _ht_feeds(dt_asset_ids):
    """Live connections between a DTC transformer asset and an HT / HT+LT pole: [{dt_asset, pole_asset, nin, pole_no, kind, lat, lon}]."""
    if not dt_asset_ids:
        return []
    return db.records(f"""
        SELECT DISTINCT x.dt_asset, p.asset_id AS pole_asset, p.nin, p.painted_pole_number AS pole_no, {net.KIND} AS kind,
               a.latitude AS lat, a.longitude AS lon
        FROM (SELECT CASE WHEN c.from_asset_id = ANY(:dt) THEN c.from_asset_id ELSE c.to_asset_id END AS dt_asset,
                     CASE WHEN c.from_asset_id = ANY(:dt) THEN c.to_asset_id ELSE c.from_asset_id END AS other
              FROM asset_connections c WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = ANY(:dt) OR c.to_asset_id = ANY(:dt))) x
        JOIN pole_asset p ON p.asset_id = x.other AND {LIVE_POLE}
        JOIN assets a ON a.id = p.asset_id
        WHERE {net.KIND} IN ('HT', 'HT+LT')""", {"dt": list(dt_asset_ids)}, limit=50000)


@net.memo
def substation_hierarchy(sid: int):
    """Counts and links at every level for one substation. Pole lists load per feeder / DTC (paginated)."""
    tree = net.substation_tree(sid)
    if not tree:
        return None
    all_dtcs = [d for f in tree["feeders"] for d in f["dtcs"]] + tree["dtcs_without_feeder"]
    feeds = _ht_feeds([d["asset_id"] for d in all_dtcs if d["asset_id"]])
    by_dt_asset = {}
    for r in feeds:
        by_dt_asset.setdefault(r["dt_asset"], []).append(
            {"asset_id": r["pole_asset"], "nin": r["nin"], "pole_no": r["pole_no"], "kind": r["kind"]})

    def dtc_node(d):
        p = d["poles"]
        fed_by = by_dt_asset.get(d["asset_id"], []) if d["asset_id"] else []
        return {"id": d["id"], "name": d["name"], "code": d["code"], "nin": d["nin"], "status": d["status"],
                "feeder_id": d["feeder_id"], "asset_id": d["asset_id"], "has_transformer_asset": bool(d["asset_id"]),
                "fed_by_ht_poles": fed_by,
                "lt_poles": p["LT"] + p["HT+LT"], "poles": p, "orphan_poles": d["orphan_poles"], "issues": d["issues"]}

    feeders, tot = [], {"feeders": 0, "ht_poles": 0, "ht_poles_feeding_dtcs": 0, "dtcs": 0, "dtcs_linked_to_ht_pole": 0,
                        "lt_poles_on_dtcs": 0, "lt_poles_without_dtc": 0, "poles_total": 0, "unspecified_poles": 0}
    for f in tree["feeders"]:
        pd = f["poles_direct"]
        dtcs = [dtc_node(d) for d in f["dtcs"]]
        feeding = {x["asset_id"] for d in dtcs for x in d["fed_by_ht_poles"]}
        node = {"id": f["id"], "name": f["name"], "code": f["code"],
                "ht_poles": pd["HT"] + pd["HT+LT"],                       # the feeder line itself
                "ht_poles_feeding_dtcs": len(feeding),
                "dtc_count": len(dtcs), "dtcs_linked_to_ht_pole": sum(1 for d in dtcs if d["fed_by_ht_poles"]),
                "lt_poles_on_dtcs": sum(d["lt_poles"] for d in dtcs),
                "lt_poles_without_dtc": pd["LT"],                          # LT poles on the feeder with no DTC recorded
                "other_poles_on_dtcs": sum(d["poles"]["HT"] + d["poles"]["UNSPECIFIED"] for d in dtcs),
                "unspecified_poles": pd["UNSPECIFIED"] + sum(d["poles"]["UNSPECIFIED"] for d in dtcs),
                "poles_total": f["poles"]["total"], "poles": f["poles"], "dtcs": dtcs}
        feeders.append(node)
        tot["feeders"] += 1
        for k in ("ht_poles", "ht_poles_feeding_dtcs", "lt_poles_on_dtcs", "lt_poles_without_dtc", "poles_total", "unspecified_poles"):
            tot[k] += node[k]
        tot["dtcs"] += node["dtc_count"]
        tot["dtcs_linked_to_ht_pole"] += node["dtcs_linked_to_ht_pole"]
    loose = [dtc_node(d) for d in tree["dtcs_without_feeder"]]
    tot["dtcs"] += len(loose)
    summ = tree["summary"]
    return {"substation": tree["substation"], "totals": tot, "feeders": feeders, "dtcs_without_feeder": loose,
            "substation_poles": {"total": summ["poles"]["total"], "connected": summ["poles_connected"], "orphan": summ["poles_orphan"],
                                 "not_linked_to_feeder_or_dtc": summ["poles_unlinked"]},
            "notes": ["HT poles = HT and HT+LT poles on the feeder line that are not assigned to a DTC.",
                      "A DTC is linked to an HT pole only when a live connection record joins that pole to the DTC's transformer asset.",
                      "LT poles of a DTC = LT and HT+LT poles assigned to it (sites.dtc_id)."]}


_POLE_COLS = f"""p.id AS pole_id, p.asset_id, p.nin, p.painted_pole_number AS pole_no, {net.KIND} AS kind, p.pole_type, p.pole_structure,
       p.pole_condition, p.pole_height, p.voltage_level, a.latitude, a.longitude,
       (SELECT count(*) FROM asset_connections c WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = p.asset_id OR c.to_asset_id = p.asset_id)) AS connections"""

# DTCs whose transformer asset has a live connection to the pole (transformer matched on nin, else through its site)
_FED_DTCS = f"""(SELECT json_agg(DISTINCT jsonb_build_object('id', m2.id, 'name', COALESCE(m2.dtc_name, m2.display_name), 'code', m2.dtc_code))
        FROM asset_connections c JOIN assets t ON t.id = CASE WHEN c.from_asset_id = p.asset_id THEN c.to_asset_id ELSE c.from_asset_id END
             AND t.asset_type_code = 'DISTRIBUTION_TRANSFORMER' AND t."isDelete" IS NOT TRUE
        LEFT JOIN sites ts ON ts.id = t.site_id
        JOIN distribution_transformer_master m2 ON m2.is_delete = 0 AND (m2.nin = t.nin OR m2.id = ts.dtc_id)
        WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = p.asset_id OR c.to_asset_id = p.asset_id))"""


def feeder_ht_poles(fid: int, page: int = 1, page_size: int = 100):
    """HT poles of a feeder line (individual details, coordinates, connections, DTCs fed). Paginated."""
    page, page_size = max(1, page), min(max(1, page_size), 1000)
    f = db.records("""SELECT f.id, f.name, f.code, f.sub_station_id, ss.name AS substation FROM feeders f
                      LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.id = :id""", {"id": fid})
    if not f:
        return None
    base = f"""FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {LIVE_POLE} JOIN assets a ON a.id = p.asset_id
               WHERE s.feeder_id = :id AND s.dtc_id IS NULL AND s."isDelete" IS NOT TRUE AND {net.KIND} IN ('HT', 'HT+LT')"""
    total = db.scalar("SELECT count(*) " + base, {"id": fid})
    rows = db.records(f"SELECT {_POLE_COLS}, {_FED_DTCS} AS feeds_dtcs {base} ORDER BY p.nin, p.id LIMIT :lim OFFSET :off",
                      {"id": fid, "lim": page_size, "off": (page - 1) * page_size})
    for r in rows:
        r["feeds_dtcs"] = r["feeds_dtcs"] or []
    return {"feeder": f[0], "page": page, "page_size": page_size, "total": total, "poles": rows}


def dtc_lt_poles(did: int, page: int = 1, page_size: int = 100):
    """A DTC, the HT pole(s) feeding it and its LT poles (paginated, with coordinates and connection status)."""
    page, page_size = max(1, page), min(max(1, page_size), 1000)
    d = db.records("""SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, m.nin, m.capacity, m.dtc_status AS status,
                             m.feeder_id, f.name AS feeder, m.sub_station_id, ss.name AS substation
                      FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id
                      LEFT JOIN sub_stations ss ON ss.id = m.sub_station_id WHERE m.id = :id""", {"id": did})
    if not d:
        return None
    dtc = d[0]
    asset = net.dt_assets_for([did]).get(did)
    xy = db.records("SELECT latitude AS lat, longitude AS lon FROM assets WHERE id = :i", {"i": asset}) if asset else []
    fed_by = [{"asset_id": r["pole_asset"], "nin": r["nin"], "pole_no": r["pole_no"], "kind": r["kind"],
               "lat": r["lat"], "lon": r["lon"]} for r in _ht_feeds([asset])] if asset else []
    base = f"""FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {LIVE_POLE} JOIN assets a ON a.id = p.asset_id
               WHERE s.dtc_id = :id AND s."isDelete" IS NOT TRUE"""
    counts = net._counts(db.records(f"SELECT {net.KIND} AS kind, count(*) AS n {base} GROUP BY 1", {"id": did}))
    rows = db.records(f"""SELECT {_POLE_COLS} {base} AND {net.KIND} IN ('LT', 'HT+LT') ORDER BY p.nin, p.id LIMIT :lim OFFSET :off""",
                      {"id": did, "lim": page_size, "off": (page - 1) * page_size})
    return {"dtc": {**dtc, "asset_id": asset, "lat": xy[0]["lat"] if xy else None, "lon": xy[0]["lon"] if xy else None},
            "fed_by_ht_poles": fed_by, "counts": counts, "lt_total": counts["LT"] + counts["HT+LT"],
            "page": page, "page_size": page_size, "poles": rows}


def pole_detail(ident: str):
    """Look a pole up by NIN or painted pole number (exact, case-insensitive). Returns a list (numbers can repeat)."""
    ident = (ident or "").strip()
    if not ident:
        return []
    rows = db.records(f"""
        SELECT {_POLE_COLS}, s.id AS site_id, ss.id AS substation_id, ss.name AS substation, {OWNER_FEEDER} AS feeder_id, fd.name AS feeder,
               s.dtc_id, COALESCE(m.dtc_name, m.display_name) AS dtc, m.dtc_code, {_FED_DTCS} AS feeds_dtcs
        FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
        JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE
        LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
        LEFT JOIN feeders fd ON fd.id = {OWNER_FEEDER}
        LEFT JOIN sub_stations ss ON ss.id = s.substation_id
        WHERE upper(p.nin) = upper(:q) OR upper(a.nin) = upper(:q) OR upper(p.painted_pole_number) = upper(:q)
        ORDER BY p.id LIMIT 10""", {"q": ident})
    for r in rows:
        r["feeds_dtcs"] = r["feeds_dtcs"] or []
        r["neighbours"] = db.records(f"""
            SELECT o.id AS asset_id, o.nin, o.asset_type_code AS type, op.painted_pole_number AS pole_no,
                   CASE WHEN op.id IS NULL THEN NULL ELSE {net.KIND.replace('p.', 'op.')} END AS kind, c.connection_type
            FROM asset_connections c JOIN assets o ON o.id = CASE WHEN c.from_asset_id = :a THEN c.to_asset_id ELSE c.from_asset_id END
            LEFT JOIN pole_asset op ON op.asset_id = o.id
            WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = :a OR c.to_asset_id = :a) ORDER BY o.id""", {"a": r["asset_id"]}, limit=50)
    return rows


def export_rows(sid: int):
    """Flat rows for the Excel report: one sheet per hierarchy level of a substation."""
    h = substation_hierarchy(sid)
    if not h:
        return []
    ss = h["substation"]["name"]
    fname = {f["id"]: f["name"] for f in h["feeders"]}
    feeders = [(ss, f["name"], f["code"], f["ht_poles"], f["ht_poles_feeding_dtcs"], f["dtc_count"], f["dtcs_linked_to_ht_pole"],
                f["lt_poles_on_dtcs"], f["lt_poles_without_dtc"], f["poles_total"]) for f in h["feeders"]]
    dtcs = [(ss, fname.get(d["feeder_id"], ""), d["name"], d["code"], d["nin"],
             ", ".join(x["nin"] or str(x["pole_no"] or "") for x in d["fed_by_ht_poles"]) or "not recorded",
             d["lt_poles"], d["poles"]["total"], "yes" if d["has_transformer_asset"] else "no")
            for f in h["feeders"] for d in f["dtcs"]] + \
           [(ss, "", d["name"], d["code"], d["nin"], ", ".join(x["nin"] or "" for x in d["fed_by_ht_poles"]) or "not recorded",
             d["lt_poles"], d["poles"]["total"], "yes" if d["has_transformer_asset"] else "no") for d in h["dtcs_without_feeder"]]
    ht = db.records(f"""SELECT fd.name AS feeder, p.nin, p.painted_pole_number AS pole_no, {net.KIND} AS kind, p.pole_type, p.pole_condition,
                               a.latitude, a.longitude, {_FED_DTCS} AS feeds
                        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {LIVE_POLE} JOIN assets a ON a.id = p.asset_id
                        JOIN feeders fd ON fd.id = s.feeder_id
                        WHERE fd.sub_station_id = :sid AND fd.is_delete = 0 AND s.dtc_id IS NULL AND s."isDelete" IS NOT TRUE AND {net.KIND} IN ('HT', 'HT+LT')
                        ORDER BY fd.name, p.nin""", {"sid": sid}, limit=200000)
    lt = db.records(f"""SELECT fd.name AS feeder, COALESCE(m.dtc_name, m.display_name) AS dtc, m.dtc_code, p.nin, p.painted_pole_number AS pole_no,
                               {net.KIND} AS kind, p.pole_type, p.pole_condition, a.latitude, a.longitude
                        FROM distribution_transformer_master m JOIN sites s ON s.dtc_id = m.id AND s."isDelete" IS NOT TRUE
                        JOIN pole_asset p ON p.site_id = s.id AND {LIVE_POLE} JOIN assets a ON a.id = p.asset_id
                        LEFT JOIN feeders fd ON fd.id = m.feeder_id
                        WHERE m.sub_station_id = :sid AND m.is_delete = 0 AND {net.KIND} IN ('LT', 'HT+LT')
                        ORDER BY fd.name, m.dtc_code, p.nin""", {"sid": sid}, limit=200000)
    s = lambda v: "" if v is None else v
    return [
        ("Hierarchy - Feeders", ["Substation", "Feeder", "Code", "HT poles", "HT poles feeding DTCs", "DTCs", "DTCs linked to an HT pole",
                                 "LT poles on DTCs", "LT poles without DTC", "Total poles"], feeders),
        ("Hierarchy - DTCs", ["Substation", "Feeder", "DTC", "Code", "NIN", "Fed by HT pole (NIN)", "LT poles", "All poles", "Transformer asset"], dtcs),
        ("Hierarchy - HT poles", ["Feeder", "NIN", "Pole number", "Kind", "Type", "Condition", "Latitude", "Longitude", "Feeds DTC"],
         [(r["feeder"], s(r["nin"]), s(r["pole_no"]), r["kind"], s(r["pole_type"]), s(r["pole_condition"]), s(r["latitude"]), s(r["longitude"]),
           ", ".join(x["name"] for x in (r["feeds"] or []))) for r in ht]),
        ("Hierarchy - LT poles", ["Feeder", "DTC", "DTC code", "NIN", "Pole number", "Kind", "Type", "Condition", "Latitude", "Longitude"],
         [(s(r["feeder"]), s(r["dtc"]), s(r["dtc_code"]), s(r["nin"]), s(r["pole_no"]), r["kind"], s(r["pole_type"]), s(r["pole_condition"]),
           s(r["latitude"]), s(r["longitude"])) for r in lt]),
    ]
