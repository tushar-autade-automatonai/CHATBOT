"""Fixed, parameterised, read-only SQL shared by the agents."""
from .. import db, network as net

SCOPE_SQL = {"substation": "s.substation_id = :sid", "feeder": "COALESCE(m.feeder_id, s.feeder_id) = :sid", "dtc": "s.dtc_id = :sid"}
POLES = """FROM pole_asset p
    JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
    JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE
    LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0
    LEFT JOIN feeders f ON f.id = COALESCE(m.feeder_id, s.feeder_id) AND f.is_delete = 0
    LEFT JOIN sub_stations ss ON ss.id = s.substation_id AND ss.is_delete = 0"""
LIMIT = 50000


def where(task, *extra):
    cond = [SCOPE_SQL[task.kind]] if task.kind in SCOPE_SQL else []
    return " AND ".join(cond + list(extra)) or "TRUE", ({"sid": task.scope_id} if task.kind in SCOPE_SQL else {})


def poles(task, category=None, orphan_only=False):
    """(columns, rows, truncated) of the live poles in scope. `category`: HT or LT (HT+LT poles count for both)."""
    extra = []
    if category:
        extra.append(f"{net.KIND} IN ('{'HT' if category == 'HT' else 'LT'}', 'HT+LT')")
    if orphan_only:
        extra.append(f"NOT {net.POLE_CONNECTED}")
    cond, params = where(task, *extra)
    return db.query(f"""SELECT a.id AS asset_id, p.nin, p.painted_pole_number AS pole_no, {net.KIND} AS kind, p.pole_type,
            p.pole_condition, ss.name AS substation, f.name AS feeder, m.dtc_name AS dtc,
            a.latitude::float8 AS lat, a.longitude::float8 AS lon, {net.POLE_CONNECTION_COUNT} AS connections
        {POLES} WHERE {cond} ORDER BY ss.name, f.name, a.id""", params, LIMIT)


def pole_counts(task):
    cond, params = where(task)
    row = db.query(f"""SELECT count(*), count(*) FILTER (WHERE {net.KIND} = 'HT'), count(*) FILTER (WHERE {net.KIND} = 'LT'),
            count(*) FILTER (WHERE {net.KIND} = 'HT+LT'), count(*) FILTER (WHERE NOT {net.POLE_CONNECTED}),
            count(DISTINCT m.id), count(DISTINCT f.id)
        {POLES} WHERE {cond}""", params, 1)[1][0]
    return dict(zip(("poles", "ht", "lt", "ht_lt", "orphan", "dtcs", "feeders"), row))


def dtcs(task, min_lt: int | None = None):
    cond = {"substation": "m.sub_station_id = :sid", "feeder": "m.feeder_id = :sid", "dtc": "m.id = :sid"}.get(task.kind, "TRUE")
    params = {"sid": task.scope_id} if task.kind != "all" else {}
    having = ""
    if min_lt is not None:
        having, params["n"] = f"HAVING count(*) FILTER (WHERE {net.KIND} IN ('LT','HT+LT')) > :n", min_lt
    return db.query(f"""SELECT m.id AS dtc_id, m.dtc_name AS dtc, m.dtc_code AS code, f.name AS feeder, m.capacity,
            count(*) FILTER (WHERE {net.KIND} IN ('LT','HT+LT')) AS lt_poles, count(p.id) AS all_poles
        FROM distribution_transformer_master m
        LEFT JOIN feeders f ON f.id = m.feeder_id AND f.is_delete = 0
        LEFT JOIN (sites s JOIN pole_asset p ON p.site_id = s.id JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE)
               ON s.dtc_id = m.id AND s."isDelete" IS NOT TRUE
        WHERE m.is_delete = 0 AND {cond}
        GROUP BY m.id, m.dtc_name, m.dtc_code, f.name, m.capacity {having}
        ORDER BY lt_poles DESC, m.id""", params, LIMIT)
