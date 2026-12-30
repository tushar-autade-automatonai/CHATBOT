"""Asset attribute validation and data-quality scores.

Every check is a fixed, parameterised read-only query. Columns are looked up in the live schema first: a check whose
columns do not exist is reported as skipped (never guessed). Results carry real asset ids/NINs and coordinates."""
from cachetools import TTLCache, cached

from . import config, db, graph, topology, network as net

LIVE = 'a."isDelete" IS NOT TRUE'
OWNER_FEEDER = "COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id)"


@cached(TTLCache(maxsize=1, ttl=600))
def _schema():
    out = {}
    for t, c in db.query("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'", limit=100000)[1]:
        out.setdefault(t, set()).add(c)
    return out


def has(table, *cols):
    return all(c in _schema().get(table, set()) for c in cols)


def _pole_scope(kind, sid):
    if kind == "substation":
        return f"(s.substation_id = :sid OR {OWNER_FEEDER} IN (SELECT id FROM feeders WHERE sub_station_id = :sid))"
    if kind == "feeder":
        return f"{OWNER_FEEDER} = :sid"
    if kind == "dtc":
        return "s.dtc_id = :sid"
    return "TRUE"


def _dtc_scope(kind, sid):
    return {"substation": "m.sub_station_id = :sid", "feeder": "m.feeder_id = :sid", "dtc": "m.id = :sid"}.get(kind, "TRUE")


POLE_FROM = """FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
               LEFT JOIN sites s ON s.id = p.site_id
               LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id"""
POLE_COLS = f"a.id AS asset_id, COALESCE(p.nin, a.nin) AS nin, {net.KIND} AS kind, a.latitude::float8 AS lat, a.longitude::float8 AS lon"

# (key, label, severity 1-3, weight, required columns, WHERE condition over POLE_FROM, detail expression)
_bbox = "a.latitude NOT BETWEEN {1} AND {3} OR a.longitude NOT BETWEEN {0} AND {2}"
POLE_CHECKS = [
    ("missing_nin", "Missing NIN", 3, 3, [("pole_asset", "nin")], "NULLIF(trim(p.nin), '') IS NULL", "'no NIN'"),
    ("nin_without_pole_number", "NIN has no pole-number part (ends in /null)", 2, 2, [("pole_asset", "nin")], "p.nin ~* '/null$'", "p.nin"),
    ("duplicate_nin", "Duplicate NIN (same NIN on several live poles)", 3, 3, [("pole_asset", "nin")],
     """p.nin IN (SELECT p2.nin FROM pole_asset p2 JOIN assets a2 ON a2.id = p2.asset_id AND a2."isDelete" IS NOT TRUE
                  GROUP BY p2.nin HAVING count(*) > 1)""",
     """(SELECT count(*) FROM pole_asset p2 JOIN assets a2 ON a2.id = p2.asset_id AND a2."isDelete" IS NOT TRUE WHERE p2.nin = p.nin)::text || ' poles share it'"""),
    ("missing_coordinates", "Missing latitude/longitude", 3, 3, [("assets", "latitude", "longitude")],
     "a.latitude IS NULL OR a.longitude IS NULL OR a.latitude = 0 OR a.longitude = 0", "'no coordinates'"),
    ("invalid_gps", "Invalid GPS (outside the service area / swapped)", 3, 3, [("assets", "latitude", "longitude")],
     "a.latitude IS NOT NULL AND a.longitude IS NOT NULL AND a.latitude <> 0 AND (" + _bbox + ")",
     "a.latitude::text || ', ' || a.longitude::text"),
    ("coordinate_copy_mismatch", "pole_asset location copy differs from the asset position", 1, 1,
     [("pole_asset", "location_code_x", "location_code_y")],
     "a.latitude IS NOT NULL AND (abs(p.location_code_x - a.latitude) > 1e-7 OR abs(p.location_code_y - a.longitude) > 1e-7)",
     "'pole record: ' || p.location_code_x::text || ', ' || p.location_code_y::text"),
    ("missing_site", "No site record", 3, 2, [("pole_asset", "site_id")], "s.id IS NULL", "'no site'"),
    ("missing_substation", "No substation mapping", 2, 2, [("sites", "substation_id")], "s.id IS NOT NULL AND s.substation_id IS NULL", "'no substation'"),
    ("missing_feeder", "No feeder mapping", 3, 3, [("sites", "feeder_id")], f"s.id IS NOT NULL AND {OWNER_FEEDER} IS NULL", "'no feeder'"),
    ("lt_without_dtc", "LT pole without a DTC", 2, 2, [("sites", "dtc_id")], f"{net.KIND} = 'LT' AND s.dtc_id IS NULL", "'LT pole, no DTC'"),
    ("hierarchy_feeder_substation", "Feeder belongs to another substation than the pole's site", 3, 2, [("sites", "substation_id", "feeder_id")],
     f"s.substation_id IS NOT NULL AND {OWNER_FEEDER} IS NOT NULL AND (SELECT f.sub_station_id FROM feeders f WHERE f.id = {OWNER_FEEDER}) IS DISTINCT FROM s.substation_id",
     f"'site substation ' || s.substation_id::text || ', feeder substation ' || COALESCE((SELECT f.sub_station_id FROM feeders f WHERE f.id = {OWNER_FEEDER})::text, '?')"),
    ("hierarchy_dtc_feeder", "Site feeder differs from its DTC's feeder", 2, 1, [("sites", "dtc_id", "feeder_id")],
     "s.dtc_id IS NOT NULL AND m.is_delete = 0 AND s.feeder_id IS NOT NULL AND m.feeder_id IS NOT NULL AND s.feeder_id <> m.feeder_id",
     "'site feeder ' || s.feeder_id::text || ', DTC feeder ' || m.feeder_id::text"),
    ("dtc_deleted", "Mapped to a deleted DTC", 3, 2, [("sites", "dtc_id")], "s.dtc_id IS NOT NULL AND (m.id IS NULL OR m.is_delete <> 0)", "'DTC ' || s.dtc_id::text"),
    ("missing_pole_number", "Missing pole number", 2, 2, [("pole_asset", "pole_number", "painted_pole_number")],
     "NULLIF(trim(p.pole_number), '') IS NULL AND NULLIF(trim(p.painted_pole_number), '') IS NULL", "'no pole / painted number'"),
    ("wrong_asset_type", "Pole record linked to a non-POLE asset", 3, 2, [("assets", "asset_type_code")], "a.asset_type_code <> 'POLE'", "a.asset_type_code"),
    ("unspecified_category", "HT/LT category not recorded", 2, 2, [("pole_asset", "pole_category")], f"{net.KIND} = 'UNSPECIFIED'", "'no category / voltage'"),
    ("voltage_inconsistent", "Voltage level contradicts the HT/LT category", 2, 2, [("pole_asset", "pole_category", "voltage_level")],
     "(p.pole_category ILIKE 'LT%' AND p.voltage_level ~* '^(11|22|33)') OR (p.pole_category ILIKE 'HT Pole%' AND p.voltage_level ILIKE 'LT%') "
     "OR (p.pole_category ILIKE 'HT%' AND NULLIF(trim(p.voltage_level), '') IS NULL)",
     "p.pole_category || ' / ' || COALESCE(p.voltage_level, 'no voltage')"),
    ("voltage_spelling", "Non-standard voltage spelling", 1, 1, [("pole_asset", "voltage_level")],
     "p.voltage_level IS NOT NULL AND p.voltage_level NOT IN ('LT', '11 kV', '22 kV', '33 kV')", "p.voltage_level"),
    ("invalid_height", "Pole height missing or implausible (outside 3–40 m)", 1, 1, [("pole_asset", "pole_height")],
     "p.pole_height IS NOT NULL AND (p.pole_height < 3 OR p.pole_height > 40)", "p.pole_height::text || ' m'"),
    ("invalid_health_index", "Asset health index outside 0–100", 1, 1, [("pole_asset", "asset_health_index")],
     "p.asset_health_index IS NOT NULL AND (p.asset_health_index < 0 OR p.asset_health_index > 100)", "p.asset_health_index::text"),
    ("missing_connection", "No connection to a non-deleted asset on a valid site", 3, 3, [("asset_connections", "from_asset_id", "to_asset_id")],
     f"""{net.CONNECTED_PARENT} IS NULL AND NOT EXISTS (SELECT 1 FROM asset_connections c
                    JOIN assets o ON o.id = CASE WHEN c.from_asset_id = a.id THEN c.to_asset_id ELSE c.from_asset_id END AND o."isDelete" IS NOT TRUE
                    LEFT JOIN sites os ON os.id = o.site_id
                    WHERE c."isDelete" IS NOT TRUE AND (c.from_asset_id = a.id OR c.to_asset_id = a.id)
                      AND NOT (os."isDelete" IS TRUE AND EXISTS (SELECT 1 FROM pole_asset op WHERE op.asset_id = o.id)))""",
     """CASE WHEN EXISTS (SELECT 1 FROM asset_connections c WHERE c."isDelete" IS NOT TRUE AND (c.from_asset_id = a.id OR c.to_asset_id = a.id))
             THEN 'only connected to deleted assets or poles at deleted sites' ELSE 'no connection record' END"""),
]
KEY_ATTRS = ["pole_type", "pole_height", "pole_category", "voltage_level", "pole_condition", "pole_structure", "pole_support",
             "earth", "number_of_stays", "cross_arm_type", "insulator_type", "installation_date"]

DTC_FROM = "FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id"
DTC_CHECKS = [
    ("dtc_missing_nin", "DTC without NIN", 3, 3, "NULLIF(trim(m.nin), '') IS NULL", "'no NIN'"),
    ("dtc_duplicate_code", "DTC code used by another live DTC in the same substation", 2, 2,
     "EXISTS (SELECT 1 FROM distribution_transformer_master o WHERE o.is_delete = 0 AND o.id <> m.id AND o.dtc_code = m.dtc_code AND o.sub_station_id IS NOT DISTINCT FROM m.sub_station_id)",
     "m.dtc_code"),
    ("dtc_missing_feeder", "DTC without feeder", 3, 3, "m.feeder_id IS NULL", "'no feeder'"),
    ("dtc_feeder_other_substation", "DTC's feeder belongs to another substation", 3, 2,
     "m.feeder_id IS NOT NULL AND f.sub_station_id IS DISTINCT FROM m.sub_station_id", "'feeder substation ' || COALESCE(f.sub_station_id::text, '?')"),
    ("dtc_missing_capacity", "DTC capacity not recorded", 1, 1, "NULLIF(trim(m.capacity), '') IS NULL", "'no capacity'"),
]


def _run_pole_check(chk, kind, sid, sample):
    key, label, sev, w, req, cond, detail = chk
    if not all(has(t, *cols) for t, *cols in req):
        return {"key": key, "label": label, "severity": sev, "skipped": "column not in this database"}
    cond = cond.format(*config.GPS_BBOX)
    where = f"{_pole_scope(kind, sid)} AND s.\"isDelete\" IS NOT TRUE" if kind != "all" else "(s.id IS NULL OR s.\"isDelete\" IS NOT TRUE)"
    if key == "missing_site":
        where = _pole_scope(kind, sid) if kind == "all" else "FALSE"
    n = db.scalar(f"SELECT count(*) {POLE_FROM} WHERE {where} AND ({cond})", {"sid": sid})
    rows = db.records(f"SELECT {POLE_COLS}, {detail} AS detail {POLE_FROM} WHERE {where} AND ({cond}) ORDER BY a.id LIMIT :n",
                      {"sid": sid, "n": sample}) if n else []
    return {"key": key, "label": label, "severity": sev, "weight": w, "count": n, "assets": rows}


def _graph_checks(kind, sid, sample):
    g = graph.get()
    S = graph.scope_nodes(g, kind if kind != "all" else "all", sid or 0)
    dups = [(a, b, ids) for (a, b), ids in g.pairs.items() if len(ids) > 1 and a in S and b in S]
    poles_in_dups = {x for a, b, _ in dups for x in (a, b) if g.nodes[x]["pole_id"] is not None}
    cross = graph.cross_feeder(g, S)
    multi = [c for c in cross if c["multiple"]]
    rules = {key: dict(key=key, label=label, severity=3, weight=0, count=0, assets=[])
             for key, label in topology.LABELS.items()}
    for key, aid, detail in topology.violations(g, S):
        check = rules[key]
        check["count"] += 1
        if len(check["assets"]) < sample:
            check["assets"].append(graph.brief(g, aid, detail=detail))
    return list(rules.values()) + [
        {"key": "duplicate_connection", "label": "Duplicate connection records (same pair recorded more than once)", "severity": 2, "weight": 2,
         "count": len(poles_in_dups), "pairs": len(dups),
         "assets": [{**graph.brief(g, a), "detail": f"{len(ids)} records with {graph.label(g, b)}: ids {', '.join(map(str, ids))}"} for a, b, ids in dups[:sample]]},
        {"key": "cross_feeder", "label": "Pole wired to another feeder's assets", "severity": 2, "weight": 2, "count": len(cross),
         "assets": [{**c, "detail": f"own feeder {c['own_feeder_name']}; also {', '.join(x or '?' for x in c['other_feeder_names'])}"} for c in cross[:sample]]},
        {"key": "multi_feeder", "label": "Pole connected to two or more other feeders", "severity": 3, "weight": 1, "count": len(multi),
         "assets": [{**c, "detail": ", ".join(x or '?' for x in c["other_feeder_names"])} for c in multi[:sample]]},
    ]


def validate(kind: str = "all", sid: int | None = None, sample: int = 50):
    """All checks for a scope ('all', 'substation', 'feeder', 'dtc')."""
    total = db.scalar(f"SELECT count(*) {POLE_FROM} WHERE {_pole_scope(kind, sid)} AND (s.id IS NULL OR s.\"isDelete\" IS NOT TRUE)", {"sid": sid})
    checks = [_run_pole_check(c, kind, sid, sample) for c in POLE_CHECKS]
    checks += _graph_checks(kind, sid, sample)
    # missing attribute values (only the attributes this database actually has)
    attrs = [c for c in KEY_ATTRS if has("pole_asset", c)]
    missing = []
    if attrs and total:
        where = f"{_pole_scope(kind, sid)} AND (s.id IS NULL OR s.\"isDelete\" IS NOT TRUE)"
        sel = ", ".join(f"count(*) FILTER (WHERE p.{c} IS NULL" + (f" OR trim(p.{c}::text) = ''" if True else "") + f") AS {c}" for c in attrs)
        r = db.records(f"SELECT {sel} {POLE_FROM} WHERE {where}", {"sid": sid})[0]
        missing = [{"attribute": c, "missing": r[c], "share": round(r[c] / total * 100, 1)} for c in attrs]
    dtotal = db.scalar(f"SELECT count(*) {DTC_FROM} WHERE m.is_delete = 0 AND {_dtc_scope(kind, sid)}", {"sid": sid})
    dchecks = []
    for key, label, sev, w, cond, detail in DTC_CHECKS:
        n = db.scalar(f"SELECT count(*) {DTC_FROM} WHERE m.is_delete = 0 AND {_dtc_scope(kind, sid)} AND ({cond})", {"sid": sid})
        rows = db.records(f"""SELECT m.id AS dtc_id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, m.nin, {detail} AS detail
                             {DTC_FROM} WHERE m.is_delete = 0 AND {_dtc_scope(kind, sid)} AND ({cond}) ORDER BY m.id LIMIT :n""",
                          {"sid": sid, "n": sample}) if n else []
        dchecks.append({"key": key, "label": label, "severity": sev, "weight": w, "count": n, "dtcs": rows})
    # transformer asset / location / HT feed (from the graph, i.e. recorded connections only)
    g = graph.get()
    ids = [r["id"] for r in db.records(f"SELECT m.id {DTC_FROM} WHERE m.is_delete = 0 AND {_dtc_scope(kind, sid)}", {"sid": sid}, limit=100000)]
    amap = net.dt_assets_for(ids)
    no_asset = [i for i in ids if i not in amap]
    no_xy = [i for i in ids if i in amap and amap[i] in g.nodes and g.nodes[amap[i]]["lat"] is None]
    no_feed = [i for i in ids if i in amap and amap[i] in g.nodes and not any(g.nodes[b]["kind"] in ("HT", "HT+LT") for b in g.adj.get(amap[i], ()))]
    names = {r["id"]: r for r in db.records("SELECT id, COALESCE(dtc_name, display_name) AS name, dtc_code AS code, nin FROM distribution_transformer_master WHERE id = ANY(:i)",
                                            {"i": list(set(no_asset + no_xy + no_feed))}, limit=100000)} if (no_asset or no_xy or no_feed) else {}
    for key, label, sev, w, lst in (("dtc_no_asset", "DTC has no transformer asset", 2, 2, no_asset),
                                    ("dtc_no_location", "DTC transformer has no coordinates", 2, 2, no_xy),
                                    ("dtc_no_ht_feed", "No HT pole connection recorded on the DTC", 2, 2, no_feed)):
        dchecks.append({"key": key, "label": label, "severity": sev, "weight": w, "count": len(lst),
                        "dtcs": [{"dtc_id": i, **{k: names.get(i, {}).get(k) for k in ("name", "code", "nin")}} for i in lst[:sample]]})
    score = quality_score(checks, dchecks, total, dtotal, missing)
    return {"scope": {"kind": kind, "id": sid}, "poles": total, "dtcs": dtotal, "score": score, "pole_checks": checks, "dtc_checks": dchecks,
            "missing_attributes": missing,
            "notes": ["Every finding is a database fact (no GIS inference). Checks whose columns are absent from the schema are marked skipped.",
                      f"Service-area box used for GPS validity: lon {config.GPS_BBOX[0]}–{config.GPS_BBOX[2]}, lat {config.GPS_BBOX[1]}–{config.GPS_BBOX[3]}."]}


def quality_score(checks, dchecks, poles, dtcs, missing):
    """0-100: weighted share of assets passing each check (plus completeness of key attributes)."""
    num = den = 0.0
    for c in checks:
        if c.get("skipped") or not poles:
            continue
        num += c["weight"] * (1 - min(c["count"], poles) / poles)
        den += c["weight"]
    for c in dchecks:
        if not dtcs:
            continue
        num += c["weight"] * (1 - min(c["count"], dtcs) / dtcs)
        den += c["weight"]
    if missing and poles:
        comp = 1 - sum(m["missing"] for m in missing) / (len(missing) * poles)
        num += 3 * comp
        den += 3
    return round(100 * num / den, 1) if den else None


def substation_scores():
    """Data-quality score of every substation that has network data."""
    subs = db.records("""SELECT ss.id, ss.name, ss.code FROM sub_stations ss WHERE ss.is_delete = 0 AND
                         (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0)
                          OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0))
                         ORDER BY ss.name""")
    out = []
    for s in subs:
        v = validate("substation", s["id"], sample=0)
        top = sorted([c for c in v["pole_checks"] + v["dtc_checks"] if c.get("count")], key=lambda c: (-c["severity"], -c["count"]))[:4]
        out.append({**s, "score": v["score"], "poles": v["poles"], "dtcs": v["dtcs"], "top_issues": [f"{c['label']}: {c['count']}" for c in top]})
    return out


def feeder_health(fid: int):
    """Feeder-wise network health: data quality + connectivity in one report."""
    v = validate("feeder", fid, sample=20)
    a = graph.analyze("feeder", fid, top=20)
    f = db.records("SELECT f.id, f.name, f.code, ss.name AS substation FROM feeders f LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.id = :i", {"i": fid})
    return {"feeder": f[0] if f else {"id": fid}, "score": v["score"], "validation": v, "connectivity": a["summary"],
            "top_cut_points": a["cut_points"][:10], "network_breaks": a["network_breaks"], "isolated": a["isolated"][:50]}
