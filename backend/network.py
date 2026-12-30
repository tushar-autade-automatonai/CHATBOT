"""
Electrical-network queries (deterministic, parameterised, read-only).

Hierarchy discovered from the real schema:
  Region -> Zone -> Circle -> Division -> Sub-division (BU) -> Substation
  Substation -> Feeder          feeders.sub_station_id
  Feeder     -> DTC             distribution_transformer_master.feeder_id (also .sub_station_id)
  DTC        -> Poles           pole_asset.site_id -> sites.dtc_id        (assignment)
  Asset wiring                  asset_connections(from_asset_id, to_asset_id)   (physical connectivity)
  DTC asset                     assets(asset_type_code='DISTRIBUTION_TRANSFORMER') matched on nin, else sites.dtc_id

Pole -> substation/feeder/DTC goes through `sites` because pole_asset.feeder_id / dtc_id are empty in this database.
"""
import difflib
import functools
import re
from cachetools import TTLCache, cached

from . import db

# HT / LT classification of a pole (pole_category first, voltage_level as fallback)
KIND = """(CASE
    WHEN p.pole_category ILIKE 'HT and LT%%' THEN 'HT+LT'
    WHEN p.pole_category ILIKE 'HT%%' THEN 'HT'
    WHEN p.pole_category ILIKE 'LT%%' THEN 'LT'
    WHEN p.voltage_level ILIKE '11%%' OR p.voltage_level ILIKE '22%%' OR p.voltage_level ILIKE '33%%' THEN 'HT'
    WHEN p.voltage_level ILIKE 'LT%%' THEN 'LT'
    ELSE 'UNSPECIFIED' END)""".replace("%%", "%")

ACTIVE_CONN = '(c."isDelete" IS NOT TRUE)'
# Orphan pole = no incoming and no outgoing connection. A virtual pole record shares its physical pole's wiring, so it is
# not an orphan when that same-site parent pole is connected.
DIRECT_CONNECTION = f"""EXISTS (SELECT 1 FROM asset_connections c WHERE {ACTIVE_CONN}
    AND p.asset_id IN (c.from_asset_id, c.to_asset_id))"""
CONNECTED_PARENT = f"""(SELECT physical.id FROM assets v
    JOIN assets physical ON physical.id = v.parent_asset_id AND physical.site_id = v.site_id
    WHERE v.id = p.asset_id AND v.is_virtual IS TRUE AND v."isDelete" IS NOT TRUE
      AND physical.asset_type_code = 'POLE' AND physical.is_virtual IS FALSE
      AND physical.is_dummy IS NOT TRUE AND physical."isDelete" IS NOT TRUE
      AND EXISTS (SELECT 1 FROM asset_connections c WHERE {ACTIVE_CONN}
                  AND physical.id IN (c.from_asset_id, c.to_asset_id)))"""
POLE_CONNECTED = f"({DIRECT_CONNECTION} OR {CONNECTED_PARENT} IS NOT NULL)"
CONNECTION_ASSET = f"CASE WHEN {DIRECT_CONNECTION} THEN p.asset_id ELSE coalesce({CONNECTED_PARENT}, p.asset_id) END"
POLE_CONNECTION_COUNT = f"""(SELECT count(*) FROM asset_connections c WHERE {ACTIVE_CONN}
    AND ({CONNECTION_ASSET}) IN (c.from_asset_id, c.to_asset_id))"""

_cache = TTLCache(maxsize=256, ttl=60)


def memo(fn):
    """60 s result cache. A cache hit replays the SQL that produced the value, so 'show SQL' stays truthful."""
    @functools.wraps(fn)
    def wrapper(*a, **k):
        key = (fn.__name__, a, tuple(sorted(k.items())))
        hit = _cache.get(key)
        if hit is not None:
            db.replay(hit[1])
            return hit[0]
        mark = db.trace_mark()
        val = fn(*a, **k)
        _cache[key] = (val, db.trace_since(mark))
        return val
    return wrapper


def _counts(rows, key="kind"):
    out = {"HT": 0, "LT": 0, "HT+LT": 0, "UNSPECIFIED": 0}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + r["n"]
    out["total"] = sum(v for k, v in out.items() if k != "total")
    return out


# ----------------------------------------------------------------- entity lookup
_STOP = {"kv", "s", "ss", "sub", "station", "substation", "stn", "substaion", "substn", "the", "of", "feeder", "dtc", "transformer", "no", "at", "in", "and"}


def _norm(s):
    # drop voltage tokens such as "33kv", "132", "11" so "33KV PANNALALNAGAR" matches "pannalalnagar"
    return [t for t in re.findall(r"[a-z0-9]+", (s or "").lower()) if t not in _STOP and not re.fullmatch(r"\d{1,3}(kv)?", t)]


@cached(TTLCache(maxsize=4, ttl=600))
def _names(kind):
    if kind == "substation":
        return db.records("SELECT id, name, code FROM sub_stations WHERE is_delete = 0 AND name IS NOT NULL", limit=200000)
    if kind == "feeder":
        return db.records("SELECT id, name, code FROM feeders WHERE is_delete = 0", limit=200000)
    if kind == "dtc":
        return db.records("SELECT id, COALESCE(dtc_name, display_name) AS name, dtc_code AS code FROM distribution_transformer_master WHERE is_delete = 0", limit=200000)
    raise ValueError(kind)


# everyday network words: one of these alone is not a name ("average pole height" must not pick feeder "POLE FACTORY")
_GENERIC = {"pole", "poles", "line", "lines", "cable", "cables", "connection", "connections", "network", "underground",
            "height", "map", "count", "total", "average", "list", "show", "power", "supply", "main", "new", "old"}


def _english():
    """Ordinary English words (system word list when present): a one-word asset name that is such a word ("MORE", "FOREST",
    "Office") only counts when written next to the kind noun ("dtc MORE", "Forest dtc"), so "more than 5 feeders" is not a DTC."""
    if "w" not in _ENG:
        words = set()
        for f in ("/usr/share/dict/words", "/usr/share/dict/american-english"):
            try:
                with open(f, encoding="utf-8", errors="ignore") as fh:
                    words |= {w.strip().lower() for w in fh if w.strip().isalpha() and w.strip().islower()}
                break
            except OSError:
                pass
        _ENG["w"] = words | {"more", "less", "than", "forest", "office", "parking", "missing", "type", "main", "new", "old", "top", "best",
                             "all", "total", "count", "near", "far", "open", "close", "light", "street", "road", "tree", "trees", "water"}
    return _ENG["w"]


_ENG = {}
_KIND_NOUN = r"(?:dtcs?|transformers?|dt|feeders?|sub[- ]?stations?|s/s|named|called)"


def _word_name_ok(tok: str, q: str) -> bool:
    t = re.escape(tok)
    return bool(re.search(rf"\b{_KIND_NOUN}\s+(?:no\.?\s+)?(?:\d+\s*kv\s+)?{t}\b|\b{t}(?:[- ]?\d+)?\s+{_KIND_NOUN}\b|[\"'`]{t}", q))


def resolve(kind: str, text: str, limit: int = 5):
    """Fuzzy-match a name/code mentioned by the user. Returns [{id,name,code,score}], best first."""
    q = (text or "").lower()
    qt = set(_norm(q))
    qnums = set(re.findall(r"\d{3,}", q))
    qsquash = "".join(_norm(q))
    out = []
    for r in _names(kind):
        nt = _norm(r["name"])
        code = str(r.get("code") or "").lower()
        score = 0.0
        if code and (code in qnums or (len(code) >= 4 and code in q)):
            score = 1.0
        elif nt:
            # per name-word: 1.0 for an exact word, else its best spelling similarity (typos such as "rangamandit")
            tok = []
            for t in nt:
                if t in qt:
                    tok.append(1.0)
                elif len(t) > 3:
                    best = max((difflib.SequenceMatcher(None, t, w).ratio() for w in qt if len(w) > 3 and w not in _english()), default=0)
                    tok.append(best if best >= 0.82 else 0.0)
                else:
                    tok.append(0.0)
            hit = sum(tok)
            if hit:
                exact = sum(1 for x in tok if x == 1.0)
                score = hit / len(nt) * 0.8 + 0.2 * (exact / max(len(qt), 1))
        if score < 0.55 and any(t in qt and len(t) >= 3 and not t.isdigit() and t not in _GENERIC for t in nt):
            score = 0.55                    # partial name: "SBH feeder" -> "11 kV SBH Colony" (ranked below fuller matches)
        if len(nt) >= 2 and len("".join(nt)) >= 6 and "".join(nt) in qsquash:
            score = max(score, 0.75)        # "polefactory" == "POLE FACTORY": same words typed without spaces (fallback only)
        if score >= 0.5 and len(nt) == 1 and nt[0] in _english() and not _word_name_ok(nt[0], q) and not (code and code in qnums):
            continue                        # "more than 5 feeders" must not pick DTC "MORE"
        if score >= 0.5:
            out.append({**r, "score": round(score, 3)})
    out.sort(key=lambda r: (-r["score"], len(r["name"] or "")))
    return out[:limit]


# ------------------------------------------------------------------- substations
@memo
def substation_has_network(sid: int) -> bool:
    return bool(db.scalar("""SELECT EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = :i AND f.is_delete = 0)
                            OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = :i AND m.is_delete = 0)""", {"i": sid}))



@memo
def list_substations(q: str = "", limit: int = 25, with_network_only: bool = True):
    where, params = ["ss.is_delete = 0"], {"lim": limit}
    if q:
        where.append("(ss.name ILIKE :q OR ss.code ILIKE :q)")
        params["q"] = f"%{q}%"
    if with_network_only and not q:
        where.append("(EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id) OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id))")
    rows = db.records(f"""
        SELECT ss.id, ss.name, ss.code, ss.voltage_level,
               (SELECT count(*) FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0) AS feeders,
               (SELECT count(*) FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0) AS dtcs
        FROM sub_stations ss WHERE {' AND '.join(where)}
        ORDER BY dtcs DESC, feeders DESC, ss.name LIMIT :lim""", params)
    return rows


def substation_info(sid: int):
    rows = db.records("""
        SELECT ss.id, ss.name, ss.code, ss.voltage_level, ss.capacity_mva, ss.district, ss.is_active,
               rg.name AS region, zn.name AS zone, ci.name AS circle, dv.name AS division,
               sd.name AS sub_division, NULLIF(sd.bu_code, '') AS bu
        FROM sub_stations ss
        LEFT JOIN regions rg ON rg.id = ss.region_id LEFT JOIN zones zn ON zn.id = ss.zone_id
        LEFT JOIN circles ci ON ci.id = ss.circle_id LEFT JOIN divisions dv ON dv.id = ss.division_id
        LEFT JOIN sub_divisions sd ON sd.id = ss.sub_division_id
        WHERE ss.id = :id""", {"id": sid})
    return rows[0] if rows else None


@memo
def substation_summary(sid: int):
    info = substation_info(sid)
    if not info:
        return None
    feeders = db.scalar("SELECT count(*) FROM feeders WHERE sub_station_id = :id AND is_delete = 0", {"id": sid})
    dtcs = db.scalar("SELECT count(*) FROM distribution_transformer_master WHERE sub_station_id = :id AND is_delete = 0", {"id": sid})
    pole_rows = db.records(f"""
        SELECT {KIND} AS kind, count(*) AS n,
               count(*) FILTER (WHERE s.dtc_id IS NOT NULL) AS on_dtc,
               count(*) FILTER (WHERE s.dtc_id IS NULL AND s.feeder_id IS NOT NULL) AS feeder_only,
               count(*) FILTER (WHERE s.dtc_id IS NULL AND s.feeder_id IS NULL) AS unlinked,
               count(*) FILTER (WHERE NOT {POLE_CONNECTED}) AS orphan
        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
        WHERE s.substation_id = :id AND s."isDelete" IS NOT TRUE GROUP BY 1""", {"id": sid})
    poles = _counts(pole_rows)
    total = poles["total"]
    out = {
        "substation": info, "feeders": feeders, "dtcs": dtcs, "poles": poles,
        "poles_on_dtc": sum(r["on_dtc"] for r in pole_rows),
        "poles_feeder_only": sum(r["feeder_only"] for r in pole_rows),
        "poles_unlinked": sum(r["unlinked"] for r in pole_rows),
        "poles_connected": total - sum(r["orphan"] for r in pole_rows),
        "poles_orphan": sum(r["orphan"] for r in pole_rows),
    }
    return out


# --------------------------------------------------------------------- hierarchy
def dt_assets_for(dtc_ids):
    """DTC id -> transformer asset id (match on nin first, then via sites.dtc_id)."""
    if not dtc_ids:
        return {}
    rows = db.records("""
        SELECT m.id AS dtc_id, a.id AS asset_id FROM distribution_transformer_master m
        JOIN assets a ON a.nin = m.nin AND a.asset_type_code = 'DISTRIBUTION_TRANSFORMER' AND a."isDelete" IS NOT TRUE
        WHERE m.id = ANY(:ids) ORDER BY a.id DESC""", {"ids": list(dtc_ids)})
    out = {r["dtc_id"]: r["asset_id"] for r in rows}
    rest = [i for i in dtc_ids if i not in out]
    if rest:
        for r in db.records("""
            SELECT s.dtc_id, min(a.id) AS asset_id FROM sites s JOIN assets a ON a.site_id = s.id
            WHERE a.asset_type_code = 'DISTRIBUTION_TRANSFORMER' AND a."isDelete" IS NOT TRUE AND s.dtc_id = ANY(:ids) GROUP BY 1""", {"ids": rest}):
            out[r["dtc_id"]] = r["asset_id"]
    return out


@memo
def substation_tree(sid: int):
    """Substation -> Feeders -> DTCs with counts at every level. Poles load lazily per DTC / feeder."""
    info = substation_info(sid)
    if not info:
        return None
    feeders = db.records("""SELECT id, name, code FROM feeders WHERE sub_station_id = :id AND is_delete = 0 ORDER BY code, name""", {"id": sid})
    dtcs = db.records("""
        SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, m.nin, m.feeder_id, m.dtc_status AS status
        FROM distribution_transformer_master m WHERE m.sub_station_id = :id AND m.is_delete = 0 ORDER BY m.dtc_code""", {"id": sid})
    # feeders referenced by DTCs but not owned by this substation (data inconsistency) are kept visible
    known = {f["id"] for f in feeders}
    extra = {d["feeder_id"] for d in dtcs if d["feeder_id"] and d["feeder_id"] not in known}
    if extra:
        feeders += db.records("SELECT id, name, code FROM feeders WHERE id = ANY(:ids)", {"ids": list(extra)})
    dtc_ids = [d["id"] for d in dtcs]
    fids = [f["id"] for f in feeders]

    pole_by_dtc = {}
    for r in db.records(f"""SELECT s.dtc_id AS k, {KIND} AS kind, count(*) AS n FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
                            WHERE s.dtc_id = ANY(:ids) AND s."isDelete" IS NOT TRUE GROUP BY 1, 2""", {"ids": dtc_ids or [0]}):
        pole_by_dtc.setdefault(r["k"], []).append(r)
    pole_by_feeder = {}
    for r in db.records(f"""SELECT s.feeder_id AS k, {KIND} AS kind, count(*) AS n FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
                            WHERE s.feeder_id = ANY(:ids) AND s.dtc_id IS NULL AND s."isDelete" IS NOT TRUE GROUP BY 1, 2""", {"ids": fids or [0]}):
        pole_by_feeder.setdefault(r["k"], []).append(r)
    orphan_by_dtc = {r["k"]: r["n"] for r in db.records(f"""
        SELECT s.dtc_id AS k, count(*) AS n FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
        WHERE s.dtc_id = ANY(:ids) AND s."isDelete" IS NOT TRUE
          AND NOT {POLE_CONNECTED}
        GROUP BY 1""", {"ids": dtc_ids or [0]})}
    assets = dt_assets_for(dtc_ids)

    by_feeder = {f["id"]: [] for f in feeders}
    by_feeder[None] = []
    for d in dtcs:
        d["poles"] = _counts(pole_by_dtc.get(d["id"], []))
        d["orphan_poles"] = orphan_by_dtc.get(d["id"], 0)
        d["asset_id"] = assets.get(d["id"])
        d["issues"] = ([] if d["asset_id"] else ["no_transformer_asset"]) + (["no_poles"] if d["poles"]["total"] == 0 else []) \
            + (["orphan_poles"] if d["orphan_poles"] else []) + ([] if d["feeder_id"] else ["no_feeder"])
        by_feeder.setdefault(d["feeder_id"], []).append(d)
    for f in feeders:
        f["dtcs"] = by_feeder.get(f["id"], [])
        f["dtc_count"] = len(f["dtcs"])
        f["poles_direct"] = _counts(pole_by_feeder.get(f["id"], []))
        f["poles"] = _counts([{"kind": k, "n": v} for k in ("HT", "LT", "HT+LT", "UNSPECIFIED")
                              for v in [sum(x["poles"][k] for x in f["dtcs"]) + f["poles_direct"][k]]])
        f["issues"] = ["no_dtc"] if not f["dtcs"] else []
    no_feeder = by_feeder.get(None, [])
    tree = {"substation": info, "summary": substation_summary(sid), "feeders": feeders,
            "dtcs_without_feeder": no_feeder}
    return tree


# ----------------------------------------------------------- graph tracing (bounded)
def trace(start_asset_ids, max_nodes: int = 1500, max_depth: int = 40):
    """
    Breadth-first walk over non-deleted asset_connections starting at the given assets.
    Index-driven (from_asset_id / to_asset_id) and capped, so it is safe on very large datasets.
    Returns (depth_by_asset, edges, truncated).
    """
    depth = {a: 0 for a in start_asset_ids}
    frontier, edges, seen_edges, d = list(depth), [], set(), 0
    truncated = False
    while frontier and d < max_depth:
        rows = db.records(f"""
            SELECT c.id, c.from_asset_id AS f, c.to_asset_id AS t, c.connection_type AS ctype, c.voltage_level AS volt
            FROM asset_connections c
            WHERE {ACTIVE_CONN} AND (c.from_asset_id = ANY(:ids) OR c.to_asset_id = ANY(:ids))""", {"ids": frontier}, limit=100000)
        d += 1
        nxt = []
        for r in rows:
            if r["id"] not in seen_edges:
                seen_edges.add(r["id"])
                edges.append(r)
            for n in (r["f"], r["t"]):
                if n not in depth:
                    if len(depth) >= max_nodes:
                        truncated = True
                        continue
                    depth[n] = d
                    nxt.append(n)
        frontier = nxt
    if frontier and d >= max_depth:
        truncated = True
    return depth, edges, truncated


def asset_labels(asset_ids):
    if not asset_ids:
        return {}
    rows = db.records(f"""
        SELECT a.id, a.nin, a.asset_type_code AS type, a.latitude, a.longitude, p.painted_pole_number AS pole_no,
               p.pole_type, p.pole_condition, {KIND} AS kind, m.dtc_name
        FROM assets a LEFT JOIN pole_asset p ON p.asset_id = a.id
        LEFT JOIN sites s ON s.id = a.site_id
        LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND a.asset_type_code = 'DISTRIBUTION_TRANSFORMER'
        WHERE a.id = ANY(:ids)""", {"ids": list(asset_ids)}, limit=5000)
    return {r["id"]: r for r in rows}


def dtc_detail(dtc_id: int, page: int = 1, page_size: int = 100, kind: str | None = None):
    """DTC + its assigned poles (paginated) + actual wiring among them, with connected/disconnected/orphan status."""
    m = db.records("""SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, m.nin, m.feeder_id,
                             f.name AS feeder, m.sub_station_id, ss.name AS substation, m.dtc_status AS status
                      FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id
                      LEFT JOIN sub_stations ss ON ss.id = m.sub_station_id WHERE m.id = :id""", {"id": dtc_id})
    if not m:
        return None
    dtc = m[0]
    asset_id = dt_assets_for([dtc_id]).get(dtc_id)
    page, page_size = max(1, page), min(max(1, page_size), 500)
    kind_sql = " AND " + KIND + " = :kind" if kind else ""
    params = {"id": dtc_id, "kind": kind, "lim": page_size, "off": (page - 1) * page_size}
    counts = _counts(db.records(f"""SELECT {KIND} AS kind, count(*) AS n FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
                                    WHERE s.dtc_id = :id AND s."isDelete" IS NOT TRUE GROUP BY 1""", params))
    poles = db.records(f"""
        SELECT p.id AS pole_id, p.asset_id, p.nin, p.painted_pole_number AS pole_no, {KIND} AS kind, p.pole_type, p.pole_condition,
               p.voltage_level, a.latitude, a.longitude,
               {POLE_CONNECTION_COUNT} AS active_connections, {CONNECTION_ASSET} AS connection_asset_id
        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) JOIN assets a ON a.id = p.asset_id
        WHERE s.dtc_id = :id AND s."isDelete" IS NOT TRUE {kind_sql}
        ORDER BY p.nin LIMIT :lim OFFSET :off""", params)
    reach, truncated = {}, False
    if asset_id:
        reach, _, truncated = trace([asset_id], max_nodes=3000)
    for p in poles:
        if p["active_connections"] == 0:
            p["status"] = "orphan"
        elif not asset_id:
            p["status"] = "unverified"       # no transformer asset to trace from
        elif p["connection_asset_id"] in reach:
            p["status"] = "connected"
        else:
            p["status"] = "truncated" if truncated else "disconnected"
    ids = [p["asset_id"] for p in poles] + ([asset_id] if asset_id else [])
    edges = []
    if len(ids) > 1:
        edges = db.records(f"""SELECT c.id, c.from_asset_id AS source, c.to_asset_id AS target, c.connection_type AS ctype, c.voltage_level AS volt,
                                      c."isDelete" AS deleted
                               FROM asset_connections c WHERE c.from_asset_id = ANY(:ids) AND c.to_asset_id = ANY(:ids)""",
                           {"ids": ids}, limit=5000)
    return {"dtc": dtc, "asset_id": asset_id, "counts": counts, "page": page, "page_size": page_size,
            "total": counts["total"] if not kind else counts.get(kind, 0), "poles": poles, "edges": edges,
            "trace_truncated": truncated}


def feeder_direct_poles(fid: int, page: int = 1, page_size: int = 100):
    """Poles at the feeder level that are not assigned to any DTC (typically HT line poles)."""
    page, page_size = max(1, page), min(max(1, page_size), 500)
    total = db.scalar("""SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
                         WHERE s.feeder_id = :id AND s.dtc_id IS NULL AND s."isDelete" IS NOT TRUE""", {"id": fid})
    poles = db.records(f"""
        SELECT p.id AS pole_id, p.asset_id, p.nin, p.painted_pole_number AS pole_no, {KIND} AS kind, p.pole_type, p.pole_condition, p.voltage_level,
               a.latitude, a.longitude,
               {POLE_CONNECTION_COUNT} AS active_connections, {CONNECTION_ASSET} AS connection_asset_id
        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) JOIN assets a ON a.id = p.asset_id
        WHERE s.feeder_id = :id AND s.dtc_id IS NULL AND s."isDelete" IS NOT TRUE
        ORDER BY p.nin LIMIT :lim OFFSET :off""", {"id": fid, "lim": page_size, "off": (page - 1) * page_size})
    for p in poles:
        p["status"] = "orphan" if p["active_connections"] == 0 else "connected"
    ids = [p["asset_id"] for p in poles]
    edges = db.records(f"""SELECT c.id, c.from_asset_id AS source, c.to_asset_id AS target, c.connection_type AS ctype, c.voltage_level AS volt,
                                  c."isDelete" AS deleted FROM asset_connections c
                           WHERE c.from_asset_id = ANY(:ids) AND c.to_asset_id = ANY(:ids)""", {"ids": ids or [0]}, limit=5000) if ids else []
    return {"feeder_id": fid, "page": page, "page_size": page_size, "total": total, "poles": poles, "edges": edges}


def feeder_poles(fid: int, kind: str | None = None, limit: int = 200):
    """All live poles on a feeder (DTC-assigned and feeder-line), optionally only HT / LT / HT+LT."""
    # same ownership rule as substation_tree(): a DTC's poles belong to the DTC's own feeder; DTC-less poles to the site's feeder
    where = "((s.dtc_id IS NULL AND s.feeder_id = :id) OR (m.is_delete = 0 AND m.feeder_id = :id)) AND s.\"isDelete\" IS NOT TRUE"
    params = {"id": fid}
    if kind:
        where += f" AND {KIND} = :k"
        params["k"] = kind if kind != "HT" else "HT"
    q = f"""FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
            LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id WHERE {where}"""
    total = db.scalar("SELECT count(*) " + q, params)
    rows = db.records(f"""SELECT p.nin, p.painted_pole_number AS pole_no, {KIND} AS kind, p.pole_type, p.pole_condition,
                                 COALESCE(m.dtc_name, 'feeder line (no DTC)') AS dtc {q} ORDER BY p.nin LIMIT :lim""", {**params, "lim": limit})
    return {"total": total, "poles": rows}


def dtc_trace(dtc_id: int, max_nodes: int = 400):
    """Walk the physical network outward from the DTC's transformer asset to the last connected poles."""
    asset_id = dt_assets_for([dtc_id]).get(dtc_id)
    if not asset_id:
        return {"error": "no_transformer_asset", "message": "This DTC has no matching transformer asset, so its physical connections cannot be traced."}
    depth, edges, truncated = trace([asset_id], max_nodes=max_nodes)
    labels = asset_labels(list(depth))
    deg = {}
    for e in edges:
        deg[e["f"]] = deg.get(e["f"], 0) + 1
        deg[e["t"]] = deg.get(e["t"], 0) + 1
    nodes = [{"asset_id": a, "depth": d, "leaf": deg.get(a, 0) <= 1 and a != asset_id, **(labels.get(a) or {})} for a, d in depth.items()]
    return {"dtc_id": dtc_id, "root_asset_id": asset_id, "nodes": nodes,
            "edges": [{"id": e["id"], "source": e["f"], "target": e["t"], "ctype": e["ctype"]} for e in edges],
            "max_depth": max(depth.values()), "truncated": truncated,
            "leaf_count": sum(1 for n in nodes if n["leaf"])}


# -------------------------------------------------------------------------- issues
@memo
def substation_issues(sid: int, limit: int = 50):
    """Orphan / disconnected / missing-link report for one substation."""
    tree = substation_tree(sid)
    if not tree:
        return None
    orphan_poles = db.records(f"""
        SELECT p.nin, p.painted_pole_number AS pole_no, {KIND} AS kind, s.dtc_id, s.feeder_id
        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
        WHERE s.substation_id = :id AND s."isDelete" IS NOT TRUE
          AND NOT {POLE_CONNECTED}
        ORDER BY p.nin LIMIT :lim""", {"id": sid, "lim": limit})
    unlinked = db.records(f"""
        SELECT p.nin, p.painted_pole_number AS pole_no, {KIND} AS kind FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)
        WHERE s.substation_id = :id AND s."isDelete" IS NOT TRUE AND s.dtc_id IS NULL AND s.feeder_id IS NULL
        ORDER BY p.nin LIMIT :lim""", {"id": sid, "lim": limit})
    deleted_conn = db.scalar("""
        SELECT count(*) FROM asset_connections c WHERE c."isDelete" IS TRUE AND EXISTS (
          SELECT 1 FROM assets a JOIN sites s ON s.id = a.site_id WHERE s.substation_id = :id AND a.id IN (c.from_asset_id, c.to_asset_id))""", {"id": sid})
    all_dtcs = [d for f in tree["feeders"] for d in f["dtcs"]] + tree["dtcs_without_feeder"]
    res = {
        "substation": tree["substation"]["name"],
        "orphan_poles": {"count": tree["summary"]["poles_orphan"], "examples": orphan_poles},
        "poles_not_linked_to_feeder_or_dtc": {"count": tree["summary"]["poles_unlinked"], "examples": unlinked},
        "dtcs_without_poles": {"count": sum(1 for d in all_dtcs if d["poles"]["total"] == 0),
                               "examples": [{"id": d["id"], "name": d["name"], "code": d["code"]} for d in all_dtcs if d["poles"]["total"] == 0][:limit]},
        "dtcs_without_transformer_asset": {"count": sum(1 for d in all_dtcs if not d["asset_id"]),
                                           "examples": [{"id": d["id"], "name": d["name"], "code": d["code"]} for d in all_dtcs if not d["asset_id"]][:limit]},
        "dtcs_without_feeder": {"count": len(tree["dtcs_without_feeder"]),
                                "examples": [{"id": d["id"], "name": d["name"], "code": d["code"]} for d in tree["dtcs_without_feeder"]][:limit]},
        "feeders_without_dtc": {"count": sum(1 for f in tree["feeders"] if not f["dtcs"]),
                                "examples": [{"id": f["id"], "name": f["name"], "code": f["code"]} for f in tree["feeders"] if not f["dtcs"]]},
        "deleted_connections_touching_substation": {"count": deleted_conn},
    }
    return res


# ------------------------------------------------------------------------ dashboard
@memo
def dashboard():
    totals = db.records(f"""
        SELECT (SELECT count(*) FROM sub_stations WHERE is_delete = 0) AS substations,
               (SELECT count(*) FROM sub_stations ss WHERE is_delete = 0 AND (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id)
                    OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id))) AS substations_with_network,
               (SELECT count(*) FROM feeders WHERE is_delete = 0) AS feeders,
               (SELECT count(*) FROM distribution_transformer_master WHERE is_delete = 0) AS dtcs,
               (SELECT count(*) FROM asset_connections c WHERE {ACTIVE_CONN}) AS connections,
               (SELECT count(*) FROM asset_connections c WHERE c."isDelete" IS TRUE) AS deleted_connections""")[0]
    poles = _counts(db.records(f"""SELECT {KIND} AS kind, count(*) AS n FROM pole_asset p JOIN sites s ON s.id = p.site_id
                                   WHERE s."isDelete" IS NOT TRUE AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) GROUP BY 1"""))
    conn = db.records(f"""
        SELECT count(*) FILTER (WHERE x.has_conn) AS connected, count(*) FILTER (WHERE NOT x.has_conn) AS disconnected FROM (
          SELECT {POLE_CONNECTED} AS has_conn
          FROM pole_asset p JOIN sites s ON s.id = p.site_id WHERE s."isDelete" IS NOT TRUE AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)) x""")[0]
    by_sub = db.records(f"""
        SELECT ss.id, ss.name, ss.code,
               (SELECT count(*) FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0) AS feeders,
               (SELECT count(*) FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0) AS dtcs,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) WHERE s.substation_id = ss.id AND s."isDelete" IS NOT TRUE) AS poles
        FROM sub_stations ss WHERE ss.is_delete = 0 AND (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id)
              OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id))
        ORDER BY poles DESC, dtcs DESC LIMIT 12""")
    by_feeder = db.records("""
        SELECT f.id, f.name, f.code, ss.name AS substation,
               (SELECT count(*) FROM distribution_transformer_master m WHERE m.feeder_id = f.id AND m.is_delete = 0) AS dtcs,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) WHERE s.feeder_id = f.id AND s."isDelete" IS NOT TRUE) AS poles
        FROM feeders f LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.is_delete = 0 ORDER BY poles DESC, dtcs DESC LIMIT 12""")
    by_dtc = db.records("""
        SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, f.name AS feeder,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE) WHERE s.dtc_id = m.id AND s."isDelete" IS NOT TRUE) AS poles
        FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id WHERE m.is_delete = 0 ORDER BY poles DESC LIMIT 12""")
    asset_types = db.records('SELECT asset_type_code AS type, count(*) AS n FROM assets WHERE "isDelete" IS NOT TRUE GROUP BY 1 ORDER BY 2 DESC')
    out = {"totals": {**totals, "poles": poles["total"], "ht_poles": poles["HT"], "lt_poles": poles["LT"],
                      "ht_lt_poles": poles["HT+LT"], "unspecified_poles": poles["UNSPECIFIED"]},
           "poles_connected": conn["connected"], "poles_disconnected": conn["disconnected"],
           "by_substation": by_sub, "by_feeder": by_feeder, "by_dtc": by_dtc, "asset_types": asset_types}
    return out
