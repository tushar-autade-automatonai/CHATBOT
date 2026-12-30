"""Audited, reversible edits of network data.

Flow (identical for chat, map and API):
  1. plan_*()  -> reads the current values with the read-only role and returns a PREVIEW (old vs new per row).
                 Nothing is written. The preview is kept server-side under a random id for PENDING_TTL_S seconds.
  2. confirm() -> one database transaction as the editor role:
                 lock the rows, re-check that every old value is still what the user saw (else abort),
                 snapshot the complete rows, UPDATE, write gis_audit.change_txn / change_item / txn_event, commit.
  3. undo() / redo() -> lock the rows, verify they still hold the values this change wrote (undo) or the values it
                 replaced (redo); on a mismatch nothing is changed unless an administrator explicitly forces it.

Only columns in EDITABLE can be written, values are bound parameters cast to the column's real type, and table/column
names are checked against the live schema before they are quoted into SQL.
"""
import datetime as dt
import decimal
import difflib
import gzip
import json
import logging
import math
import re
import threading
import time
import uuid
from pathlib import Path

from cachetools import TTLCache, cached
from fastapi import HTTPException

from . import auth, config, db, network as net, writedb

log = logging.getLogger("msedcl.edits")

# ------------------------------------------------------------------------------------------------ schema / whitelist
# columns maintained automatically (set on every write, never compared or restored)
META = {
    "assets": {"updated_at": "now()", "updated_by": ":_who"},
    "sites": {"updated_at": "now()", "updated_by": ":_who"},
    "asset_connections": {"updated_at": "now()", "updated_by": ":_who"},
    "distribution_transformer_master": {"updated_at": "now()"},
    "pole_asset": {},
}
FIXED_EDITABLE = {
    "assets": {"latitude", "longitude", "geom"},
    "sites": {"latitude", "longitude", "geom", "substation_id", "substation_code", "substation_name", "substation_display_name",
              "feeder_id", "feeder_code", "feeder_name", "feeder_display_name", "dtc_id", "dtc_code", "dtc_name", "dtc_display_name"},
    "asset_connections": {"isDelete", "deleted_at", "deleted_by"},
}
NOT_EDITABLE = {
    "pole_asset": {"id", "asset_id", "site_id"},
    "distribution_transformer_master": {"id", "nin", "dtc_code", "is_delete", "deleted_at", "deleted_by", "created_at", "created_by",
                                        "updated_by", "updated_at"},
}
# reachable only through their dedicated operations (mapping, move), not "set attribute"
MAPPING_ONLY = {
    "pole_asset": {"location_code_x", "location_code_y"},
    "distribution_transformer_master": {"feeder_id", "feeder_1_id", "feeder_2_id", "sub_station_id", "circle_id", "division_id",
                                        "region_id", "sub_division_id", "zone_id"},
}
ADMIN_ONLY = {"pole_asset": {"nin", "pole_number_id"}}
CAST = {"numeric": "numeric", "int2": "smallint", "int4": "integer", "int8": "bigint", "float8": "double precision", "float4": "real",
        "bool": "boolean", "date": "date", "timestamptz": "timestamptz", "timestamp": "timestamp", "varchar": "varchar",
        "text": "text", "jsonb": "jsonb", "bpchar": "text"}


@cached(TTLCache(maxsize=1, ttl=600))
def columns():
    """{table: {column: udt_name}} for the editable tables, from the live schema."""
    out = {}
    for t, c, udt in db.query("""SELECT table_name, column_name, udt_name FROM information_schema.columns
                                 WHERE table_schema = 'public' AND table_name = ANY(:t) ORDER BY table_name, ordinal_position""",
                              {"t": list(META)}, limit=5000)[1]:
        out.setdefault(t, {})[c] = udt
    return out


def editable(table: str) -> set:
    cols = columns().get(table, {})
    if table in FIXED_EDITABLE:
        return {c for c in FIXED_EDITABLE[table] if c in cols}
    return {c for c in cols if c not in NOT_EDITABLE.get(table, set())}


def attribute_columns(table: str) -> list:
    """Columns a user may set through 'set <field> of <asset> to <value>'."""
    return sorted(editable(table) - MAPPING_ONLY.get(table, set()))


def _q(col: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", col):
        raise ValueError(f"bad column name {col!r}")
    return '"' + col + '"'


def _read_expr(table, col):
    return f"ST_AsEWKT({_q(col)})" if columns()[table][col] == "geometry" else f"{_q(col)}::text"


def _write_expr(table, col, pname):
    udt = columns()[table][col]
    if udt == "geometry":
        return f"ST_GeomFromEWKT(CAST(:{pname} AS text))"
    return f"CAST(:{pname} AS {CAST.get(udt, 'text')})"


# ------------------------------------------------------------------------------------------------ value normalisation
_TRUE = {"true", "t", "yes", "y", "1", "on", "present", "provided", "available"}
_FALSE = {"false", "f", "no", "n", "0", "off", "absent", "not provided", "not available", "none"}
_NULL = {"null", "none", "empty", "blank", "missing", "clear", "nothing", "-", "na", "n/a"}


class BadValue(ValueError):
    pass


def normalize(table: str, col: str, value):
    """Python/user value -> the text PostgreSQL returns for that value after the cast (None for NULL)."""
    udt = columns()[table][col]
    if value is None:
        return None
    s = str(value).strip()
    if s.lower() in _NULL and udt not in ("varchar", "text") or s == "":
        return None
    if udt in ("numeric", "float8", "float4"):
        try:
            d = decimal.Decimal(s)
        except decimal.InvalidOperation:
            raise BadValue(f"{col} needs a number, got “{s}”")
        if not d.is_finite():
            raise BadValue(f"{col} needs a finite number")
        return format(d.normalize(), "f") if udt == "numeric" else repr(float(d))
    if udt in ("int2", "int4", "int8"):
        if not re.fullmatch(r"[+-]?\d+", s):
            raise BadValue(f"{col} needs a whole number, got “{s}”")
        return str(int(s))
    if udt == "bool":
        if s.lower() in _TRUE:
            return "true"
        if s.lower() in _FALSE:
            return "false"
        raise BadValue(f"{col} is yes/no, got “{s}”")
    if udt == "date":
        try:
            return dt.date.fromisoformat(s).isoformat()
        except ValueError:
            m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", s)
            if m:
                try:
                    return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
                except ValueError:
                    pass
            raise BadValue(f"{col} needs a date (YYYY-MM-DD or DD-MM-YYYY), got “{s}”")
    if udt == "geometry":
        return s
    if s.lower() in _NULL:
        return None
    return s


def _same(table, col, a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    udt = columns()[table][col]
    if udt in ("numeric", "float8", "float4", "int2", "int4", "int8"):
        try:
            return decimal.Decimal(a) == decimal.Decimal(b)
        except decimal.InvalidOperation:
            return a == b
    if udt == "bool":
        return a[:1].lower() == b[:1].lower()
    return a == b


@cached(TTLCache(maxsize=256, ttl=300))
def domain(table: str, col: str):
    """Existing distinct values of a short text column (None if the column is free text)."""
    if columns()[table].get(col) not in ("varchar", "text"):
        return None
    rows = db.query(f"SELECT {_q(col)} AS v, count(*) AS n FROM {table} WHERE {_q(col)} IS NOT NULL AND {_q(col)} <> '' "
                    f"GROUP BY 1 ORDER BY 2 DESC LIMIT 41", limit=41)[1]
    return [r[0] for r in rows] if 0 < len(rows) <= 40 else None


def check_domain(table, col, val, warnings):
    """Category-like columns: snap case to an existing value, warn if the value is new."""
    dom = domain(table, col)
    if val is None or not dom:
        return val
    for v in dom:
        if v.lower() == val.lower():
            return v
    close = difflib.get_close_matches(val, dom, n=3, cutoff=0.6)
    warnings.append(f"“{val}” is a new value for {col} (existing: {', '.join(dom[:8])}{'…' if len(dom) > 8 else ''})"
                    + (f" — did you mean {' / '.join(close)}?" if close else "."))
    return val


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def destination(lat, lon, metres, bearing):
    """Great-circle destination using the same Earth radius as haversine_m."""
    phi, theta = math.radians(lat), math.radians(bearing)
    arc = metres / 6371008.8
    end = math.asin(math.sin(phi) * math.cos(arc) + math.cos(phi) * math.sin(arc) * math.cos(theta))
    delta = math.atan2(math.sin(theta) * math.sin(arc) * math.cos(phi),
                       math.cos(arc) - math.sin(phi) * math.sin(end))
    return math.degrees(end), (lon + math.degrees(delta) + 180) % 360 - 180


def in_bbox(lat, lon):
    mnlon, mnlat, mxlon, mxlat = config.GPS_BBOX
    return mnlat <= lat <= mxlat and mnlon <= lon <= mxlon


# ------------------------------------------------------------------------------------------------ asset resolution
_POLE_SELECT = f"""
    SELECT a.id AS asset_id, p.id AS pole_id, a.site_id, COALESCE(p.nin, a.nin) AS nin, p.pole_number AS pole_no,
           p.painted_pole_number AS painted_no, {net.KIND} AS kind, a.latitude AS lat, a.longitude AS lon,
           s.substation_id, ss.name AS substation, COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id) AS feeder_id,
           fd.name AS feeder, s.dtc_id, COALESCE(m.dtc_name, m.display_name) AS dtc
    FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
    LEFT JOIN sites s ON s.id = p.site_id
    LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
    LEFT JOIN feeders fd ON fd.id = COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id)
    LEFT JOIN sub_stations ss ON ss.id = s.substation_id"""


def _num(v):
    return float(v) if v is not None else None


def find_poles(ident: str, limit: int = 25):
    """Every live pole the identifier can mean, exact matches only (never fuzzy for edits)."""
    ident = (ident or "").strip().strip(".,;:'\"")
    if not ident:
        return []
    m = re.fullmatch(r"(?:asset\s*(?:id)?\s*[:#]?\s*|#|id\s*[:#]?\s*)(\d+)", ident, re.I)
    if m:
        return db.records(_POLE_SELECT + " WHERE a.id = :i", {"i": int(m.group(1))})
    rows = db.records(_POLE_SELECT + """ WHERE upper(p.nin) = upper(:q) OR upper(a.nin) = upper(:q) OR upper(p.pole_number_id) = upper(:q)
                                         OR upper(p.painted_pole_number) = upper(:q) ORDER BY a.id LIMIT :n""", {"q": ident, "n": limit})
    if rows:
        return rows
    m = re.fullmatch(r"(?:(HT|LT)[\s/-]*)?PL[\s/#-]*0*(\d{1,6})", ident, re.I)        # PL123, PL-123, PL/0123, LT PL 7
    if m:
        kind = (m.group(1) or "").upper()
        num = m.group(2)
        rows = db.records(_POLE_SELECT + """ WHERE (p.nin ~* :rx OR p.pole_number ~ :nx)""" +
                          (f" AND {net.KIND} IN ('{kind}', 'HT+LT')" if kind else "") + " ORDER BY a.id LIMIT :n",
                          {"rx": rf"/PL/0*{num}$", "nx": rf"^0*{num}$", "n": limit})
        return rows
    if re.fullmatch(r"\d{1,6}", ident):
        return db.records(_POLE_SELECT + " WHERE p.pole_number ~ :nx OR p.painted_pole_number = :q ORDER BY a.id LIMIT :n",
                          {"nx": rf"^0*{int(ident)}$", "q": ident, "n": limit})
    return []


def find_dtcs(ident: str, limit: int = 10):
    ident = (ident or "").strip().strip(".,;:'\"")
    sel = """SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, m.nin, m.feeder_id, f.name AS feeder,
                    m.sub_station_id, ss.name AS substation
             FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id
             LEFT JOIN sub_stations ss ON ss.id = m.sub_station_id WHERE m.is_delete = 0 AND """
    m = re.fullmatch(r"(?:id\s*[:#]?\s*|#)(\d+)", ident, re.I)
    if m:
        return db.records(sel + "m.id = :i", {"i": int(m.group(1))})
    rows = db.records(sel + "(upper(m.dtc_code) = upper(:q) OR upper(m.nin) = upper(:q) OR upper(m.dtc_name) = upper(:q) OR upper(m.display_name) = upper(:q)) ORDER BY m.id LIMIT :n",
                      {"q": ident, "n": limit})
    if rows:
        return rows
    if re.fullmatch(r"\d+", ident):              # "DTC 123" with no code 123: the database id
        return db.records(sel + "m.id = :i", {"i": int(ident)})
    hits = [h for h in net.resolve("dtc", ident) if h["score"] >= 0.8]
    if hits:
        return db.records(sel + "m.id = ANY(:ids) ORDER BY m.id", {"ids": [h["id"] for h in hits[:limit]]})
    return []


def find_feeders(ident: str):
    ident = (ident or "").strip().strip(".,;:'\"")
    sel = "SELECT f.id, f.name, f.code, f.sub_station_id, ss.name AS substation FROM feeders f LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.is_delete = 0 AND "
    rows = db.records(sel + "(upper(f.code) = upper(:q) OR upper(f.name) = upper(:q) OR upper(f.display_name) = upper(:q))", {"q": ident})
    if rows:
        return rows
    m = re.fullmatch(r"(?:id\s*[:#]?\s*|#)?(\d+)", ident, re.I)
    if m:
        rows = db.records(sel + "f.id = :i", {"i": int(m.group(1))})
        if rows:
            return rows
    hits = net.resolve("feeder", ident)
    if hits and hits[0]["score"] >= 0.6:
        top = [h["id"] for h in hits if h["score"] >= hits[0]["score"] - 0.02]
        return db.records(sel + "f.id = ANY(:ids)", {"ids": top})
    return []


def asset_row(asset_id: int):
    rows = db.records("""SELECT a.id, a.nin, a.asset_type_code, a.latitude AS lat, a.longitude AS lon, a.site_id, a."isDelete" AS deleted
                         FROM assets a WHERE a.id = :i""", {"i": asset_id})
    return rows[0] if rows else None


def dtc_asset(dtc_id: int):
    return net.dt_assets_for([dtc_id]).get(dtc_id)


# ------------------------------------------------------------------------------------------------ pending previews
_pending: dict = {}
_lock = threading.Lock()


def _store(plan: dict) -> dict:
    now = time.time()
    with _lock:
        for k in [k for k, v in _pending.items() if v["expires"] < now]:
            _pending.pop(k, None)
        plan["id"] = uuid.uuid4().hex
        plan["expires"] = now + config.PENDING_TTL_S
        _pending[plan["id"]] = plan
    return public(plan)


def pending_count() -> int:
    """Previewed changes still waiting for a yes."""
    now = time.time()
    with _lock:
        return sum(1 for v in _pending.values() if v["expires"] >= now)


def get_pending(pid: str):
    with _lock:
        p = _pending.get(pid or "")
    if not p or p["expires"] < time.time():
        return None
    return p


def cancel(pid: str) -> bool:
    with _lock:
        return _pending.pop(pid or "", None) is not None


def public(plan: dict) -> dict:
    """What the browser gets: the table of changes, never SQL."""
    rows = []
    for it in plan["items"]:
        for c in it["new"]:
            rows.append({"table": it["table"], "row_id": it["pk"], "asset_id": it.get("asset_id"), "nin": it.get("nin"), "label": it.get("label"),
                         "field": c, "old": it["old"].get(c), "new": it["new"][c]})
    return {"pending_id": plan.get("id"), "op": plan["op"], "summary": plan["summary"], "warnings": plan["warnings"],
            "blocked": plan.get("blocked"), "row_count": len(plan["items"]), "field_changes": len(rows), "changes": rows[:500],
            "changes_truncated": len(rows) > 500, "bulk": len(plan["items"]) >= config.BULK_THRESHOLD, "needs_role": plan["needs_role"],
            "map": plan.get("map"), "expires_in_s": int(plan["expires"] - time.time()) if plan.get("expires") else None}


def _item(table, pk, new: dict, asset_id=None, nin=None, label=None):
    return {"table": table, "pk": int(pk), "new": new, "asset_id": asset_id, "nin": nin, "label": label, "old": {}}


def _finish(op, summary, items, warnings, request_text, source, needs_role="editor", blocked=None, map_info=None, user=None):
    """Fill current values, drop no-op fields, store the preview."""
    by_table = {}
    for it in items:
        bad = set(it["new"]) - editable(it["table"])
        if bad:
            raise BadValue(f"{', '.join(sorted(bad))} cannot be changed on {it['table']}")
        by_table.setdefault(it["table"], []).append(it)
    for table, its in by_table.items():
        cols = sorted({c for it in its for c in it["new"]})
        cur = {r["id"]: r for r in db.records(
            f"SELECT id, {', '.join(_read_expr(table, c) + ' AS ' + _q(c) for c in cols)} FROM {table} WHERE id = ANY(:ids)",
            {"ids": [it["pk"] for it in its]}, limit=100000)}
        for it in its:
            if it["pk"] not in cur:
                raise BadValue(f"{table} row {it['pk']} does not exist")
            for c in list(it["new"]):
                old = cur[it["pk"]][c]
                if _same(table, c, old, it["new"][c]):
                    del it["new"][c]
                else:
                    it["old"][c] = old
    items = [it for it in items if it["new"]]
    if not items and not blocked:
        blocked = "Nothing to change: the database already holds these values."
    limit = config.BULK_LIMIT["admin"]
    if len(items) > limit:
        blocked = f"This would change {len(items)} rows; the limit for one operation is {limit}. Narrow the scope."
    plan = {"op": op, "summary": summary, "items": items, "warnings": warnings, "blocked": blocked, "needs_role": needs_role,
            "request_text": (request_text or "")[:1000], "source": source, "map": map_info,
            "created_by": (user or {}).get("username")}
    if blocked:
        plan["expires"] = 0
        return public(plan)
    return _store(plan)


# ------------------------------------------------------------------------------------------------ planners
def plan_move(asset_id: int, lat, lon, request_text="", source="api", user=None):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        raise BadValue("Latitude and longitude must be numbers.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise BadValue(f"({lat}, {lon}) is not a valid latitude/longitude.")
    a = asset_row(asset_id)
    if not a or a["deleted"]:
        raise BadValue(f"No live asset with id {asset_id}.")
    lat_s, lon_s = normalize("assets", "latitude", round(lat, 8)), normalize("assets", "longitude", round(lon, 8))
    warnings, needs = [], "editor"
    if not in_bbox(lat, lon):
        if in_bbox(lon, lat):
            raise BadValue(f"({lat}, {lon}) is outside Maharashtra but ({lon}, {lat}) is inside — latitude and longitude look swapped.")
        warnings.append(f"({lat}, {lon}) is outside the configured service area {config.GPS_BBOX}; only an administrator can save it.")
        needs = "admin"
    dist = haversine_m(a["lat"], a["lon"], lat, lon) if a["lat"] is not None and a["lon"] is not None else None
    if dist is not None and dist > config.MOVE_MAX_M:
        warnings.append(f"This moves the asset {dist / 1000:.1f} km; moves over {config.MOVE_MAX_M / 1000:.0f} km need an administrator.")
        needs = "admin"
    elif dist is not None and dist > config.MOVE_WARN_M:
        warnings.append(f"Large move: {dist:,.0f} m from the recorded position — check the coordinates.")
    label = f"{a['asset_type_code']} {a['nin']}"
    items = [_item("assets", a["id"], {"latitude": lat_s, "longitude": lon_s, "geom": f"SRID=4326;POINT({lon_s} {lat_s})"},
                   asset_id=a["id"], nin=a["nin"], label=label)]
    # pole_asset keeps a copy of the coordinates (location_code_x = latitude, location_code_y = longitude): keep it in step
    for p in db.records("SELECT id, location_code_x::float8 AS x, location_code_y::float8 AS y FROM pole_asset WHERE asset_id = :a", {"a": a["id"]}):
        if None not in (a["lat"], a["lon"], p["x"], p["y"]) and abs(p["x"] - a["lat"]) < 1e-9 and abs(p["y"] - a["lon"]) < 1e-9:
            items.append(_item("pole_asset", p["id"], {"location_code_x": normalize("pole_asset", "location_code_x", lat_s),
                                                        "location_code_y": normalize("pole_asset", "location_code_y", lon_s)},
                               asset_id=a["id"], nin=a["nin"], label=label + " (pole record copy of the coordinates)"))
    # the site moves too when it holds only this asset at the same position (sites are unique per lat/lon)
    if a["site_id"]:
        s = db.records("""SELECT s.id, s.latitude::float8 AS lat, s.longitude::float8 AS lon,
                                 (SELECT count(*) FROM assets x WHERE x.site_id = s.id AND x."isDelete" IS NOT TRUE) AS n,
                                 EXISTS (SELECT 1 FROM sites o WHERE o.latitude = CAST(:la AS numeric) AND o.longitude = CAST(:lo AS numeric)
                                         AND NOT o."isDelete" AND o.id <> s.id) AS taken
                          FROM sites s WHERE s.id = :s""", {"s": a["site_id"], "la": lat_s, "lo": lon_s})
        if s:
            s = s[0]
            same = None not in (a["lat"], a["lon"], s["lat"], s["lon"]) and abs(s["lat"] - a["lat"]) < 1e-9 and abs(s["lon"] - a["lon"]) < 1e-9
            if s["n"] == 1 and same and not s["taken"]:
                items.append(_item("sites", s["id"], {"latitude": lat_s, "longitude": lon_s, "geom": f"SRID=4326;POINT({lon_s} {lat_s})"},
                                   asset_id=a["id"], nin=a["nin"], label=label + " (its site)"))
            elif s["n"] > 1:
                warnings.append(f"The asset shares site #{s['id']} with {s['n'] - 1} other asset(s); the site location is left unchanged.")
            elif s["taken"]:
                warnings.append("Another site already exists at exactly these coordinates; only the asset is moved, not its site record.")
    map_info = {"asset_id": a["id"], "before": [a["lat"], a["lon"]] if None not in (a["lat"], a["lon"]) else None, "after": [lat, lon],
                "distance_m": round(dist, 1) if dist is not None else None}
    move = f"{dist:,.1f} m" if dist is not None else "from no recorded position"
    return _finish("move_asset", f"Move {label} to ({lat_s}, {lon_s}) — {move}", items, warnings, request_text, source, needs, map_info=map_info, user=user)


def resolve_field(table: str, word: str):
    """User wording -> real column. Returns (column, candidates)."""
    cols = attribute_columns(table)
    w = re.sub(r"[^a-z0-9]+", "_", (word or "").lower()).strip("_")
    if not w:
        return None, []
    syn = {"height": "pole_height", "condition": "pole_condition" if table == "pole_asset" else "condition", "type": "pole_type" if table == "pole_asset" else "dtc_type",
           "category": "pole_category", "voltage": "voltage_level", "structure": "pole_structure", "painted_number": "painted_pole_number",
           "number": "pole_number", "pole_no": "pole_number", "name": "dtc_name", "kva": "capacity", "rating": "capacity",
           "remarks": "surveyor_remarks", "tree": "tree_encroachment", "cutpoint": "cut_point", "endpoint": "end_point",
           "stays": "number_of_stays", "circuits": "no_of_circuits", "health": "asset_health_index"}
    for cand in (w, syn.get(w), f"pole_{w}", f"dtc_{w}", f"{w}s"):
        if cand and cand in cols:
            return cand, [cand]
    close = difflib.get_close_matches(w, cols, n=4, cutoff=0.72)
    part = [c for c in cols if w in c]
    cands = list(dict.fromkeys(close + part))[:6]
    return (cands[0], cands) if len(cands) == 1 else (None, cands)


def _set_values(table, fields: dict, user, warnings):
    out = {}
    for word, val in fields.items():
        col, cands = resolve_field(table, word)
        if not col:
            hint = f" Did you mean: {', '.join(cands)}?" if cands else f" Editable fields include: {', '.join(attribute_columns(table)[:25])}…"
            raise BadValue(f"“{word}” is not an editable field of {table}.{hint}")
        if col in ADMIN_ONLY.get(table, set()) and not auth.allowed(user or {}, "admin"):
            warnings.append(f"{col} is an identifier; only an administrator can change it.")
        v = normalize(table, col, val)
        if table == "pole_asset" and col == "pole_height" and v is not None and not (3 <= float(v) <= 40):
            raise BadValue(f"Pole height {v} m is outside the plausible range 3–40 m.")
        if columns()[table][col] in ("numeric", "int4", "int2", "int8") and v is not None and float(v) < 0 and col not in ("altitude",):
            raise BadValue(f"{col} cannot be negative.")
        out[col] = check_domain(table, col, v, warnings)
    return out


def plan_set_attribute(kind: str, target_id: int, fields: dict, request_text="", source="api", user=None):
    warnings = []
    if kind == "pole":
        rows = db.records(_POLE_SELECT + " WHERE a.id = :i", {"i": target_id})
        if not rows:
            raise BadValue(f"No live pole with asset id {target_id}.")
        p = rows[0]
        new = _set_values("pole_asset", fields, user, warnings)
        needs = "admin" if set(new) & ADMIN_ONLY["pole_asset"] else "editor"
        label = f"{p['kind']} pole {p['nin']}"
        items = [_item("pole_asset", p["pole_id"], new, asset_id=p["asset_id"], nin=p["nin"], label=label)]
        summary = f"Set {', '.join(f'{k} = {v!r}' for k, v in new.items())} on {label} (asset {p['asset_id']})"
        return _finish("set_attribute", summary, items, warnings, request_text, source, needs, user=user,
                       map_info={"asset_id": p["asset_id"], "substation_id": p["substation_id"]})
    if kind == "dtc":
        d = find_dtcs(f"#{target_id}")
        if not d:
            raise BadValue(f"No live DTC with id {target_id}.")
        d = d[0]
        new = _set_values("distribution_transformer_master", fields, user, warnings)
        label = f"DTC {d['name']} ({d['code']})"
        items = [_item("distribution_transformer_master", d["id"], new, asset_id=dtc_asset(d["id"]), nin=d["nin"], label=label)]
        return _finish("set_attribute", f"Set {', '.join(f'{k} = {v!r}' for k, v in new.items())} on {label}", items, warnings,
                       request_text, source, user=user)
    raise BadValue("Attributes can be set on poles and DTCs.")


def scope_poles(scope_kind: str, scope_id: int, pole_kind: str | None = None):
    where = {"substation": "s.substation_id = :i", "dtc": "s.dtc_id = :i",
             "feeder": "((s.dtc_id IS NULL AND s.feeder_id = :i) OR (m.is_delete = 0 AND m.feeder_id = :i))"}[scope_kind]
    kf = ""
    if pole_kind == "HT":
        kf = f" AND {net.KIND} IN ('HT', 'HT+LT')"
    elif pole_kind == "LT":
        kf = f" AND {net.KIND} IN ('LT', 'HT+LT')"
    return db.records(_POLE_SELECT + f' WHERE {where} AND s."isDelete" IS NOT TRUE{kf} ORDER BY a.id', {"i": scope_id}, limit=100000)


def plan_bulk_set(scope_kind, scope_id, scope_name, field, value, pole_kind=None, only_if=None, request_text="", source="api", user=None):
    """Set one pole attribute on every pole of a substation / feeder / DTC, optionally only where it is missing or equals a value."""
    warnings = []
    new = _set_values("pole_asset", {field: value}, user, warnings)
    col, val = next(iter(new.items()))
    poles = scope_poles(scope_kind, scope_id, pole_kind)
    if only_if is not None:
        cur = {r["id"]: r["v"] for r in db.records(f"SELECT id, {_q(col)}::text AS v FROM pole_asset WHERE id = ANY(:ids)",
                                                   {"ids": [p["pole_id"] for p in poles]}, limit=100000)}
        if only_if == "missing":
            poles = [p for p in poles if cur.get(p["pole_id"]) in (None, "")]
        else:
            want = normalize("pole_asset", col, only_if)
            poles = [p for p in poles if cur.get(p["pole_id"]) is not None and _same("pole_asset", col, cur[p["pole_id"]], want)]
    items = [_item("pole_asset", p["pole_id"], {col: val}, asset_id=p["asset_id"], nin=p["nin"], label=f"{p['kind']} pole {p['nin']}") for p in poles]
    needs = "admin" if col in ADMIN_ONLY["pole_asset"] else "editor"
    cond = "" if only_if is None else (f" where {col} is missing" if only_if == "missing" else f" where {col} = {only_if!r}")
    what = f"{pole_kind + ' ' if pole_kind else ''}poles"
    summary = f"Set {col} = {val!r} on {what} of {scope_kind} {scope_name}{cond}"
    plan = _finish("bulk_set_attribute", summary, items, warnings, request_text, source, needs, user=user)
    if not plan.get("blocked") and plan["row_count"] > config.BULK_LIMIT["editor"]:
        plan["warnings"].append(f"{plan['row_count']} rows: more than an Editor may change at once ({config.BULK_LIMIT['editor']}); an Administrator must confirm.")
        plan["needs_role"] = "admin"
        _pending[plan["pending_id"]]["needs_role"] = "admin"
    return plan


def _feeder(fid):
    r = db.records("""SELECT f.id, f.code, f.name, f.display_name, f.sub_station_id, ss.code AS ss_code, ss.name AS ss_name, ss.display_name AS ss_display
                      FROM feeders f LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.id = :i AND f.is_delete = 0""", {"i": fid})
    return r[0] if r else None


def plan_map_dtc_feeder(dtc_id: int, feeder_id: int, request_text="", source="api", user=None):
    d = find_dtcs(f"#{dtc_id}")
    f = _feeder(feeder_id)
    if not d or not f:
        raise BadValue("Unknown DTC or feeder.")
    d = d[0]
    warnings, needs = [], "editor"
    if d["feeder_id"] == f["id"]:
        raise BadValue(f"DTC {d['name']} is already on feeder {f['name']}.")
    if d["sub_station_id"] and f["sub_station_id"] != d["sub_station_id"]:
        warnings.append(f"Feeder {f['name']} belongs to substation {f['ss_name']}, the DTC is under {d['substation']}: moving a DTC "
                        "to another substation needs an administrator.")
        needs = "admin"
    label = f"DTC {d['name']} ({d['code']})"
    new = {"feeder_id": str(f["id"])}
    if f["sub_station_id"] != d["sub_station_id"]:
        new["sub_station_id"] = str(f["sub_station_id"])
    items = [_item("distribution_transformer_master", d["id"], new, asset_id=dtc_asset(d["id"]), nin=d["nin"], label=label)]
    # keep the denormalised feeder columns of the DTC's sites in step
    for s in db.records('SELECT id FROM sites WHERE dtc_id = :d AND "isDelete" IS NOT TRUE ORDER BY id', {"d": d["id"]}, limit=100000):
        sn = {"feeder_id": str(f["id"]), "feeder_code": f["code"], "feeder_name": f["name"], "feeder_display_name": f["display_name"]}
        if new.get("sub_station_id"):
            sn.update({"substation_id": str(f["sub_station_id"]), "substation_code": f["ss_code"], "substation_name": f["ss_name"],
                       "substation_display_name": f["ss_display"]})
        items.append(_item("sites", s["id"], sn, label=f"site #{s['id']} of {label}"))
    warnings.append("Connections are not changed: the DTC's recorded HT feed connection (if any) still points to its old HT pole.")
    return _finish("map_dtc_feeder", f"Move {label} from feeder {d['feeder'] or 'none'} to feeder {f['name']}", items, warnings,
                   request_text, source, needs, user=user)


def plan_map_pole(asset_id: int, dtc_id: int | None = None, feeder_id: int | None = None, request_text="", source="api", user=None):
    """Assign a pole to a DTC (LT side) or directly to a feeder (HT side, no DTC). Changes its site record."""
    rows = db.records(_POLE_SELECT + " WHERE a.id = :i", {"i": asset_id})
    if not rows:
        raise BadValue(f"No live pole with asset id {asset_id}.")
    p = rows[0]
    if not p["site_id"]:
        raise BadValue("This pole has no site record to map.")
    warnings, needs = [], "editor"
    if dtc_id:
        d = find_dtcs(f"#{dtc_id}")
        if not d:
            raise BadValue(f"No DTC with id {dtc_id}.")
        d = d[0]
        if not d["feeder_id"]:
            raise BadValue(f"DTC {d['name']} has no feeder recorded; map the DTC to a feeder first.")
        f = _feeder(d["feeder_id"])
        dm = db.records("SELECT dtc_code, dtc_name, display_name FROM distribution_transformer_master WHERE id = :i", {"i": d["id"]})[0]
        new = {"dtc_id": str(d["id"]), "dtc_code": dm["dtc_code"], "dtc_name": dm["dtc_name"], "dtc_display_name": dm["display_name"]}
        target = f"DTC {d['name']} ({d['code']})"
        if p["kind"] == "HT":
            warnings.append("This is an HT pole; HT poles normally belong to a feeder, not a DTC.")
    else:
        f = _feeder(feeder_id)
        if not f:
            raise BadValue(f"No feeder with id {feeder_id}.")
        new = {"dtc_id": None, "dtc_code": None, "dtc_name": None, "dtc_display_name": None}
        target = f"feeder {f['name']} (no DTC)"
    new.update({"feeder_id": str(f["id"]), "feeder_code": f["code"], "feeder_name": f["name"], "feeder_display_name": f["display_name"]})
    if p["substation_id"] != f["sub_station_id"]:
        warnings.append(f"The pole is under substation {p['substation']}; the new {target} is under {f['ss_name']} — needs an administrator.")
        needs = "admin"
        new.update({"substation_id": str(f["sub_station_id"]), "substation_code": f["ss_code"], "substation_name": f["ss_name"],
                    "substation_display_name": f["ss_display"]})
    others = db.records("""SELECT a.id, a.nin, a.asset_type_code FROM assets a WHERE a.site_id = :s AND a.id <> :a AND a."isDelete" IS NOT TRUE""",
                        {"s": p["site_id"], "a": asset_id}, limit=50)
    if others:
        warnings.append(f"The pole shares its site with {len(others)} other asset(s) ({', '.join((o['nin'] or str(o['id'])) for o in others[:5])}); "
                        "they move to the new mapping too.")
    label = f"{p['kind']} pole {p['nin']}"
    items = [_item("sites", p["site_id"], {k: (None if v is None else str(v)) for k, v in new.items()}, asset_id=asset_id, nin=p["nin"], label=label + " (site)")]
    return _finish("map_pole", f"Assign {label} (asset {asset_id}) to {target}", items, warnings, request_text, source, needs, user=user)


def plan_remove_connections(conn_ids: list, reason: str, request_text="", source="api", user=None):
    rows = db.records("""SELECT c.id, c.from_asset_id, c.to_asset_id, fa.nin AS fnin, ta.nin AS tnin, c."isDelete" AS del
                         FROM asset_connections c JOIN assets fa ON fa.id = c.from_asset_id JOIN assets ta ON ta.id = c.to_asset_id
                         WHERE c.id = ANY(:ids)""", {"ids": [int(i) for i in conn_ids]}, limit=10000)
    if not rows:
        raise BadValue("No such connection records.")
    who = "gis:" + ((user or {}).get("username") or "unknown")
    items = [_item("asset_connections", r["id"], {"isDelete": "true", "deleted_at": dt.datetime.now(dt.timezone.utc).isoformat(), "deleted_by": who},
                   asset_id=r["from_asset_id"], nin=r["fnin"], label=f"connection #{r['id']} {r['fnin']} → {r['tnin']}")
             for r in rows if not r["del"]]
    for it in items:
        it["new"]["deleted_at"] = normalize("asset_connections", "deleted_at", it["new"]["deleted_at"])
    return _finish("remove_connection", f"Soft-delete {len(items)} connection record(s): {reason}", items,
                   ["Connections are soft-deleted (isDelete = true); undo restores them."], request_text, source, user=user)


# ------------------------------------------------------------------------------------------------ apply / undo / redo
def _lock_and_read(conn, table, pk, cols):
    r = writedb.records(f"SELECT {', '.join(_read_expr(table, c) + ' AS ' + _q(c) for c in cols)} FROM {table} WHERE id = :pk FOR UPDATE",
                        {"pk": pk}, conn=conn)
    if not r:
        raise HTTPException(409, f"{table} row {pk} no longer exists.")
    return r[0]


def _write(conn, table, pk, values: dict, who: str):
    sets, params = [], {"pk": pk, "_who": who}
    for i, (c, v) in enumerate(values.items()):
        params[f"v{i}"] = v
        sets.append(f"{_q(c)} = " + ("NULL" if v is None else _write_expr(table, c, f"v{i}")))
    for c, expr in META.get(table, {}).items():
        if c in columns()[table] and c not in values:
            sets.append(f"{_q(c)} = {expr}")
    if ":_who" not in " ".join(sets):
        params.pop("_who")
    writedb.execute(conn, f"UPDATE {table} SET {', '.join(sets)} WHERE id = :pk", params)
    return _lock_and_read(conn, table, pk, list(values))


def _check_wiring(conn, changes):
    """Check changed pole classifications and restored edges in the writing transaction."""
    poles, restored = [], []
    for table, pk, values in changes:
        if table == "pole_asset" and {"pole_category", "voltage_level"} & values.keys():
            poles.append(pk)
        if table == "asset_connections" and "isDelete" in values and str(values["isDelete"]).lower() not in _TRUE:
            restored.append(pk)
    if not poles and not restored:
        return
    from . import graph, topology
    # The editor can read pole categories. Equipment voltages are read-only in the network graph.
    rows = writedb.records(f"""
        WITH endpoints AS (
          SELECT a.id, a.asset_type_code AS type, p.id AS pole_id, {net.KIND} AS kind
          FROM assets a LEFT JOIN pole_asset p ON p.asset_id = a.id
          WHERE a."isDelete" IS NOT TRUE
        )
        SELECT c.id, f.id AS src, t.id AS dst, f.type AS src_type, t.type AS dst_type,
               f.kind AS src_kind, t.kind AS dst_kind
        FROM asset_connections c JOIN endpoints f ON f.id=c.from_asset_id JOIN endpoints t ON t.id=c.to_asset_id
        WHERE c."isDelete" IS NOT TRUE AND
              (c.id = ANY(:restored) OR f.pole_id = ANY(:poles) OR t.pole_id = ANY(:poles))""",
        {"poles": poles, "restored": restored}, conn=conn)
    equipment = graph.get(fresh=True).nodes if restored else {}
    for row in rows:
        def endpoint(side):
            return dict(type=row[side + "_type"], kind=row[side + "_kind"],
                        kv=equipment.get(row[side], {}).get("kv"))
        issue = topology.connection(endpoint("src"), endpoint("dst"))
        if issue:
            raise HTTPException(409, f"Connection #{row['id']}: {topology.LABELS[issue]}. Nothing was saved.")


def _diff(table, cur: dict, expected: dict):
    return {c: {"expected": expected[c], "found": cur[c]} for c in expected if not _same(table, c, cur[c], expected[c])}


def _backup_file(txn_id, rows):
    d = Path(config.BACKUP_DIR)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}_{txn_id}.json.gz"
    with gzip.open(f, "wt", encoding="utf-8") as fh:
        json.dump(rows, fh, default=str)
    return str(f)


def _invalidate():
    from . import graph
    net._cache.clear()
    graph.invalidate()


def confirm(pid: str, user: dict):
    plan = get_pending(pid)
    if not plan:
        raise HTTPException(404, "This preview has expired or was already used. Ask again to get a fresh preview.")
    auth.require(user, "editor")
    if not auth.allowed(user, plan["needs_role"]):
        raise HTTPException(403, f"This change needs an Administrator ({'; '.join(plan['warnings'][-1:])}).")
    for it in plan["items"]:
        if set(it["new"]) & ADMIN_ONLY.get(it["table"], set()):
            auth.require(user, "admin")
    if len(plan["items"]) > config.BULK_LIMIT[user["role"]]:
        raise HTTPException(403, f"{len(plan['items'])} rows exceed the {user['role']} limit of {config.BULK_LIMIT[user['role']]}.")
    with _lock:
        if _pending.pop(pid, None) is None:
            raise HTTPException(409, "This preview is already being applied.")
    txn_id = str(uuid.uuid4())
    who = f"gis:{user['username']}"
    bulk = len(plan["items"]) >= config.BULK_THRESHOLD
    from . import graph
    try:
        with writedb.begin() as conn:
            conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            stale, befores = [], []
            for it in plan["items"]:
                cur = _lock_and_read(conn, it["table"], it["pk"], list(it["new"]))
                d = _diff(it["table"], cur, it["old"])
                if d:
                    stale.append({"table": it["table"], "row_id": it["pk"], "label": it["label"], "changed": d})
                full = writedb.records(f"SELECT to_jsonb(t) AS j FROM {it['table']} t WHERE id = :pk", {"pk": it["pk"]}, conn=conn)[0]["j"]
                befores.append(full)
            if stale:
                raise HTTPException(409, {"message": "The data changed after the preview was made; nothing was saved. Ask again for a fresh preview.",
                                          "stale": stale[:20]})
            backup = _backup_file(str(txn_id), [{"table": it["table"], "id": it["pk"], "row": b} for it, b in zip(plan["items"], befores)]) if bulk else None
            # network snapshot of the affected feeders before the change (for "compare with previous version")
            graph.snapshot_affected(conn, [it.get("asset_id") for it in plan["items"]], reason=f"before change {txn_id}", txn_id=str(txn_id))
            writedb.execute(conn, """INSERT INTO gis_audit.change_txn (txn_id, actor, actor_role, source, op, summary, request_text, state, item_count, is_bulk, backup_file)
                                     VALUES (:t, :a, :r, :s, :op, :sum, :req, 'applied', :n, :b, :bf)""",
                            {"t": txn_id, "a": user["username"], "r": user["role"], "s": plan["source"], "op": plan["op"], "sum": plan["summary"],
                             "req": plan["request_text"], "n": len(plan["items"]), "b": bulk, "bf": backup})
            for seq, (it, before) in enumerate(zip(plan["items"], befores), 1):
                after = _write(conn, it["table"], it["pk"], it["new"], who)
                writedb.execute(conn, """INSERT INTO gis_audit.change_item (txn_id, seq, table_name, row_pk, asset_id, nin, label, old_values, new_values, row_before)
                                         VALUES (:t, :seq, :tb, :pk, :aid, :nin, :lb, CAST(:o AS jsonb), CAST(:n AS jsonb), CAST(:rb AS jsonb))""",
                                {"t": txn_id, "seq": seq, "tb": it["table"], "pk": it["pk"], "aid": it.get("asset_id"), "nin": it.get("nin"),
                                 "lb": it.get("label"), "o": json.dumps(it["old"]), "n": json.dumps(after), "rb": json.dumps(before, default=str)})
            _check_wiring(conn, ((it["table"], it["pk"], it["new"]) for it in plan["items"]))
            writedb.execute(conn, "INSERT INTO gis_audit.txn_event (txn_id, event, actor, actor_role) VALUES (:t, 'apply', :a, :r)",
                            {"t": txn_id, "a": user["username"], "r": user["role"]})
    except HTTPException:
        raise
    except Exception as e:
        log.exception("confirm failed")
        msg = str(getattr(e, "orig", e)).splitlines()[0][:300]
        raise HTTPException(500, f"The change was rolled back; nothing was saved ({msg}).")
    _invalidate()
    log.info("change %s applied by %s: %s", txn_id, user["username"], plan["summary"])
    return {"txn_id": str(txn_id), "state": "applied", "summary": plan["summary"], "rows": len(plan["items"]), "backup_file": backup,
            "map": plan.get("map")}


def _txn(txn_id):
    try:
        uuid.UUID(str(txn_id))
    except ValueError:
        raise HTTPException(400, "Not a valid change id.")
    t = writedb.records("SELECT * FROM gis_audit.change_txn WHERE txn_id = :t", {"t": str(txn_id)})
    if not t:
        raise HTTPException(404, "No such change.")
    items = writedb.records("SELECT * FROM gis_audit.change_item WHERE txn_id = :t ORDER BY seq", {"t": str(txn_id)})
    return t[0], items


def _resolve_txn_ref(ref: str, user: dict, want_state: str):
    """'last' -> the user's most recent change in the wanted state; a full or 8+ char prefix id -> that change."""
    if ref in (None, "", "last"):
        if want_state == "applied":
            sql = "SELECT txn_id FROM gis_audit.change_txn WHERE state = 'applied' AND actor = :a ORDER BY created_at DESC LIMIT 1"
        else:     # most recently undone
            sql = """SELECT t.txn_id FROM gis_audit.change_txn t JOIN gis_audit.txn_event e ON e.txn_id = t.txn_id AND e.event = 'undo'
                     WHERE t.state = 'undone' AND e.actor = :a ORDER BY e.at DESC LIMIT 1"""
        r = writedb.records(sql, {"a": user["username"]})
        if not r:
            raise HTTPException(404, "You have no change to " + ("undo." if want_state == "applied" else "redo."))
        return r[0]["txn_id"]
    ref = str(ref).strip().lower()
    if re.fullmatch(r"[0-9a-f]{8}", ref) or re.fullmatch(r"[0-9a-f-]{8,36}", ref):
        r = writedb.records("SELECT txn_id FROM gis_audit.change_txn WHERE txn_id::text LIKE :p ORDER BY created_at DESC LIMIT 2", {"p": ref + "%"})
        if len(r) == 1:
            return r[0]["txn_id"]
        if len(r) > 1:
            raise HTTPException(400, "That id prefix matches more than one change; give more characters.")
    raise HTTPException(404, f"No change with id {ref}.")


def _restored_map(item, direction):
    # The audit delta omits the unchanged coordinate of a single-axis move.
    def point(delta):
        row = {**item["row_before"], **delta}
        if row.get("latitude") is None or row.get("longitude") is None:
            return None
        return [float(row["latitude"]), float(row["longitude"])]
    before, after = point(item["old_values"]), point(item["new_values"])
    if direction == "undo":
        before, after = after, before
    return {"asset_id": item["asset_id"], "before": before, "after": after}


def _flip(txn_ref, user, force, direction):
    auth.require(user, "editor")
    want = "applied" if direction == "undo" else "undone"
    txn_id = _resolve_txn_ref(txn_ref, user, want)
    t, items = _txn(txn_id)
    if t["state"] != want:
        raise HTTPException(409, f"Change {str(txn_id)[:8]} is already {t['state']}.")
    if t["actor"] != user["username"] and not auth.allowed(user, "admin"):
        raise HTTPException(403, f"Change {str(txn_id)[:8]} was made by {t['actor']}; only they or an administrator can {direction} it.")
    if force:
        auth.require(user, "admin")
    who = f"gis:{user['username']}"
    try:
        with writedb.begin() as conn:
            conn.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            conflicts = []
            for it in reversed(items) if direction == "undo" else items:
                expect = it["new_values"] if direction == "undo" else it["old_values"]
                cur = _lock_and_read(conn, it["table_name"], it["row_pk"], list(expect))
                d = _diff(it["table_name"], cur, expect)
                if d:
                    conflicts.append({"table": it["table_name"], "row_id": it["row_pk"], "label": it["label"], "changed": d})
            if conflicts and not force:
                raise HTTPException(409, {"message": f"Cannot {direction} change {str(txn_id)[:8]}: {len(conflicts)} row(s) were modified after it. "
                                                     "Nothing was changed. An administrator can force it, which overwrites the later edits.",
                                          "conflicts": conflicts[:20]})
            graph.snapshot_affected(conn, [it["asset_id"] for it in items], reason=f"before {direction} of {txn_id}", txn_id=str(txn_id))
            for it in reversed(items) if direction == "undo" else items:
                target = it["old_values"] if direction == "undo" else it["new_values"]
                _write(conn, it["table_name"], it["row_pk"], target, who)
            if direction == "redo":          # undo only returns to a state that already existed, so it is never blocked
                _check_wiring(conn, ((it["table_name"], it["row_pk"], it["new_values"]) for it in items))
            writedb.execute(conn, "UPDATE gis_audit.change_txn SET state = :s, last_event_at = now() WHERE txn_id = :t",
                            {"s": "undone" if direction == "undo" else "applied", "t": str(txn_id)})
            writedb.execute(conn, """INSERT INTO gis_audit.txn_event (txn_id, event, actor, actor_role, forced, note)
                                     VALUES (:t, :e, :a, :r, :f, :n)""",
                            {"t": str(txn_id), "e": direction, "a": user["username"], "r": user["role"], "f": bool(conflicts),
                             "n": f"overwrote {len(conflicts)} later-modified row(s)" if conflicts else None})
    except HTTPException:
        raise
    except Exception as e:
        log.exception("%s failed", direction)
        raise HTTPException(500, f"The {direction} was rolled back; nothing changed ({str(getattr(e, 'orig', e)).splitlines()[0][:300]}).")
    _invalidate()
    log.info("change %s %s by %s", txn_id, direction, user["username"])
    m = None
    for it in items:
        if it["table_name"] == "assets" and {"latitude", "longitude"} & it["old_values"].keys():
            m = _restored_map(it, direction)
            break
    return {"txn_id": str(txn_id), "state": "undone" if direction == "undo" else "applied", "summary": t["summary"], "rows": len(items),
            "forced": bool(conflicts), "map": m}


def undo(txn_ref, user, force=False):
    return _flip(txn_ref, user, force, "undo")


def redo(txn_ref, user, force=False):
    return _flip(txn_ref, user, force, "redo")


from . import graph  # noqa: E402  (graph imports nothing from this module at load time)


# ------------------------------------------------------------------------------------------------ history / reports
def history(asset_id: int | None = None, nin: str | None = None, actor: str | None = None, txn_id: str | None = None, limit: int = 50):
    where, p = [], {"n": min(max(limit, 1), 500)}
    if asset_id:
        where.append("t.txn_id IN (SELECT txn_id FROM gis_audit.change_item WHERE asset_id = :aid)")
        p["aid"] = asset_id
    if nin:
        where.append("t.txn_id IN (SELECT txn_id FROM gis_audit.change_item WHERE upper(nin) = upper(:nin))")
        p["nin"] = nin
    if actor:
        where.append("t.actor = :actor")
        p["actor"] = actor
    if txn_id:
        where.append("t.txn_id::text LIKE :tid")
        p["tid"] = str(txn_id).lower() + "%"
    txns = writedb.records(f"""SELECT t.txn_id, t.created_at, t.actor, t.actor_role, t.source, t.op, t.summary, t.request_text, t.state,
                                      t.item_count, t.is_bulk, t.backup_file, t.last_event_at
                               FROM gis_audit.change_txn t {('WHERE ' + ' AND '.join(where)) if where else ''}
                               ORDER BY t.created_at DESC LIMIT :n""", p)
    if not txns:
        return []
    ids = [t["txn_id"] for t in txns]
    items = writedb.records("""SELECT txn_id, seq, table_name, row_pk, asset_id, nin, label, old_values, new_values
                               FROM gis_audit.change_item WHERE txn_id = ANY(CAST(:ids AS uuid[])) ORDER BY txn_id, seq""", {"ids": ids})
    events = writedb.records("""SELECT txn_id, event, actor, actor_role, at, forced, note FROM gis_audit.txn_event
                                WHERE txn_id = ANY(CAST(:ids AS uuid[])) ORDER BY at""", {"ids": ids})
    by = {t["txn_id"]: {**t, "items": [], "events": []} for t in txns}
    for it in items:
        if asset_id and it["asset_id"] != asset_id and len(by[it["txn_id"]]["items"]) > 50:
            continue
        by[it["txn_id"]]["items"].append(it)
    for e in events:
        by[e["txn_id"]]["events"].append(e)
    return list(by.values())


def change_rows(txns):
    """Flat before/after rows for CSV/Excel reports."""
    out = []
    for t in txns:
        for it in t["items"]:
            for c in it["new_values"]:
                out.append([str(t["txn_id"]), t["created_at"], t["actor"], t["op"], t["state"], it["table_name"], it["row_pk"], it["asset_id"],
                            it["nin"], c, it["old_values"].get(c), it["new_values"].get(c)])
    return ["change id", "time", "user", "operation", "state", "table", "row id", "asset id", "NIN", "field", "before", "after"], out
