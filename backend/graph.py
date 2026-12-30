"""Electrical connectivity graph built ONLY from recorded asset_connections (never from geographic proximity).

Nodes are live assets; an edge is a live asset_connections record (several records between the same pair are one
electrical edge, reported as duplicates). Sources are the substation-side equipment that feeds a network
(incoming feeder, busbar, power transformer, switchgear, circuit breaker); for a DTC scope the transformer is the source.

Analyses: components (isolated sections / network breaks), endpoints, junctions, cut points (poles with 2+ recorded outgoing
connections, with the assets downstream of each), bridges with the number of assets each would cut off, upstream/downstream of an asset, source-to-asset trace,
recorded-direction problems, cross-feeder links, DTC outgoing LT circuits, and network snapshots for comparison.
"""
import json
import logging
import threading
import time
from collections import defaultdict, deque

from . import db, network as net

log = logging.getLogger("msedcl.graph")
SOURCE_TYPES = ("INCOMING_FEEDER", "BUSBAR", "POWER_TRANSFORMER", "SWITCH_GEAR", "CIRCUIT_BREAKER")
SOURCE_RANK = {t: i for i, t in enumerate(SOURCE_TYPES)}
_lock = threading.Lock()
_state = {"g": None, "at": 0.0}
TTL_S = 60
CRITICAL = 10          # a cut point that would isolate at least this many assets is "critical"


class Graph:
    def __init__(self, nodes, edges):
        self.nodes = nodes                  # id -> dict
        self.edges = edges                  # [(cid, a, b, ctype, kv)]
        self.adj = defaultdict(set)
        self.out_n = defaultdict(set)
        self.in_n = defaultdict(set)
        self.pairs = defaultdict(list)
        for cid, a, b, _ct, _kv in edges:
            self.adj[a].add(b)
            self.adj[b].add(a)
            self.out_n[a].add(b)
            self.in_n[b].add(a)
            self.pairs[(min(a, b), max(a, b))].append(cid)


def _load():
    t0 = time.time()
    kind = net.KIND
    nodes = {}
    for r in db.records(f"""
            SELECT a.id, a.asset_type_code AS type, a.nin, a.latitude::float8 AS lat, a.longitude::float8 AS lon, a.site_id, a.is_dummy, a.parent_asset_id,
                   CASE WHEN a.is_virtual AND p.id IS NOT NULL THEN {net.CONNECTED_PARENT} END AS connected_parent,
                   COALESCE(bb.voltage_kv, lf.voltage_kv, inc.voltage_kv, cb.rated_voltage_kv::text) AS kv,
                   p.id AS pole_id, CASE WHEN p.id IS NULL THEN NULL ELSE {kind} END AS kind, p.pole_number AS pole_no,
                   s.substation_id, s.dtc_id, COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id) AS feeder_id,
                   (s."isDelete" IS TRUE) AS site_deleted
            FROM assets a LEFT JOIN pole_asset p ON p.asset_id = a.id LEFT JOIN sites s ON s.id = a.site_id
            LEFT JOIN busbar bb ON bb.asset_id = a.id
            LEFT JOIN line_feeder lf ON lf.asset_id = a.id
            LEFT JOIN incoming_feeder inc ON inc.asset_id = a.id
            LEFT JOIN cable cb ON cb.asset_id = a.id
            LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
            WHERE a."isDelete" IS NOT TRUE""", limit=200000):
        if r["lat"] in (0, None) or r["lon"] in (0, None):
            r["lat"] = r["lon"] = None
        r["dtc_master"] = None
        nodes[r["id"]] = r
    # transformer assets -> their DTC record (same rule as the rest of the app)
    dm = db.records("SELECT id, feeder_id, sub_station_id, dtc_name AS name, dtc_code AS code FROM distribution_transformer_master WHERE is_delete = 0", limit=200000)
    amap = net.dt_assets_for([d["id"] for d in dm])
    for d in dm:
        a = amap.get(d["id"])
        if a in nodes:
            n = nodes[a]
            n["dtc_master"] = d["id"]
            n["dtc_name"], n["dtc_code"] = d["name"], d["code"]
            n["feeder_id"] = d["feeder_id"] or n["feeder_id"]
            n["substation_id"] = d["sub_station_id"] or n["substation_id"]
    for r in db.records("""SELECT a.id, ss.id AS sid FROM assets a JOIN sub_stations ss ON ss.code = a.nin AND ss.is_delete = 0
                           WHERE a.asset_type_code = 'SUB_STATION' AND a."isDelete" IS NOT TRUE""", limit=200000):
        nodes[r["id"]]["substation_id"] = r["sid"]
    edges = [(r[0], r[1], r[2], r[3], r[4]) for r in db.query(
        """SELECT c.id, c.from_asset_id, c.to_asset_id, c.connection_type, c.voltage_level FROM asset_connections c
           WHERE c."isDelete" IS NOT TRUE ORDER BY c.id""", limit=500000)[1]
        if r[1] in nodes and r[2] in nodes]
    log.info("graph loaded: %d nodes, %d edges in %.2fs", len(nodes), len(edges), time.time() - t0)
    return Graph(nodes, edges)


def get(fresh=False) -> Graph:
    with _lock:
        if fresh or _state["g"] is None or time.time() - _state["at"] > TTL_S:
            _state["g"] = _load()
            _state["at"] = time.time()
        return _state["g"]


def invalidate():
    with _lock:
        _state["g"] = None


# ------------------------------------------------------------------------------------------------ labels
def label(g: Graph, a: int) -> str:
    n = g.nodes.get(a)
    if not n:
        return f"asset {a}"
    if n["type"] == "POLE" and n["kind"]:
        return f"{n['kind']} pole {n['nin']}"
    if n["dtc_master"]:
        return f"DTC {n.get('dtc_name')} ({n.get('dtc_code')})"
    return f"{(n['type'] or 'asset').replace('_', ' ').title()} {n['nin'] or a}"


def brief(g: Graph, a: int, **extra):
    n = g.nodes[a]
    return {"asset_id": a, "label": label(g, a), "type": n["type"], "kind": n["kind"], "nin": n["nin"], "lat": n["lat"], "lon": n["lon"],
            "feeder_id": n["feeder_id"], "dtc_id": n["dtc_master"] or n["dtc_id"], **extra}


def is_source(g, a):
    return g.nodes[a]["type"] in SOURCE_TYPES


def _is_network_node(n):
    """Poles, DTC transformers and the substation are scope members; everything else is equipment reached through wiring."""
    return n["pole_id"] is not None or n["dtc_master"] is not None or n["type"] == "SUB_STATION"


# ------------------------------------------------------------------------------------------------ scope
def _member(n):
    """Poles on a deleted site are not part of the network (same rule as the rest of the application)."""
    return not (n["pole_id"] is not None and n["site_deleted"])


def scope_nodes(g: Graph, kind: str, sid: int, hops: int = 4) -> set:
    S = _scope_nodes(g, kind, sid, hops)
    return {a for a in S if _member(g.nodes[a])}


def _scope_nodes(g: Graph, kind: str, sid: int, hops: int = 4) -> set:
    if kind == "dtc":
        core = {a for a, n in g.nodes.items() if (n["dtc_id"] == sid and n["pole_id"] is not None) or n["dtc_master"] == sid}
    elif kind == "feeder":
        core = {a for a, n in g.nodes.items() if n["feeder_id"] == sid and (_is_network_node(n) or g.adj.get(a))}
    elif kind == "substation":
        feeders = {r["id"] for r in db.records("SELECT id FROM feeders WHERE sub_station_id = :s AND is_delete = 0", {"s": sid})}
        core = {a for a, n in g.nodes.items() if (n["substation_id"] == sid or n["feeder_id"] in feeders) and (_is_network_node(n) or g.adj.get(a))}
    elif kind == "all":
        core = {a for a, n in g.nodes.items() if _is_network_node(n) or g.adj.get(a)}
    else:
        raise ValueError(kind)
    if kind == "all":
        return core
    # follow wiring through equipment only (pillars, RMUs, switches, breakers, cable route points), never into other poles/DTCs
    frontier = set(core)
    out = set(core)
    for _ in range(hops):
        nxt = set()
        for a in frontier:
            for b in g.adj.get(a, ()):
                if b not in out and not _is_network_node(g.nodes[b]):
                    nxt.add(b)
        out |= nxt
        frontier = nxt
        if not frontier:
            break
    return out


def _components(g, S):
    seen, comps = set(), []
    for s in S:
        if s in seen:
            continue
        comp, q = [], deque([s])
        seen.add(s)
        while q:
            a = q.popleft()
            comp.append(a)
            for b in g.adj.get(a, ()):
                if b in S and b not in seen:
                    seen.add(b)
                    q.append(b)
        comps.append(comp)
    comps.sort(key=len, reverse=True)
    return comps


def _pick_root(g, comp, kind, sid):
    if kind == "dtc":
        for a in comp:
            if g.nodes[a]["dtc_master"] == sid:
                return a, "transformer"
    src = [a for a in comp if is_source(g, a)]
    if src:
        return min(src, key=lambda a: (SOURCE_RANK[g.nodes[a]["type"]], a)), "source"
    return None, None


def _tarjan(g, S, root):
    """Iterative DFS from root over the simple graph restricted to S.
    Returns order, parent, disc, low, size (subtree sizes)."""
    disc, low, parent, size = {root: 0}, {root: 0}, {root: None}, {}
    order, t = [root], 1
    stack = [(root, iter(sorted(b for b in g.adj.get(root, ()) if b in S)))]
    while stack:
        v, it = stack[-1]
        nxt = next(it, None)
        if nxt is None:
            stack.pop()
            size[v] = 1 + sum(size[c] for c in g.adj.get(v, ()) if c in S and parent.get(c) == v and c in size)
            p = parent[v]
            if p is not None:
                low[p] = min(low[p], low[v])
            continue
        if nxt not in disc:
            parent[nxt] = v
            disc[nxt] = low[nxt] = t
            t += 1
            order.append(nxt)
            stack.append((nxt, iter(sorted(b for b in g.adj.get(nxt, ()) if b in S))))
        elif nxt != parent[v]:
            low[v] = min(low[v], disc[nxt])
    return order, parent, disc, low, size


def _type_counts(g, ids):
    c = defaultdict(int)
    for a in ids:
        n = g.nodes[a]
        c[(n["kind"] + " pole") if n["kind"] else ("DTC" if n["dtc_master"] else (n["type"] or "asset").replace("_", " ").lower())] += 1
    return dict(c)


def _down_recorded(g, v, cset):
    """Assets reached from v by following recorded outgoing connections inside the scope (v itself excluded)."""
    seen, q = {v}, deque([v])
    while q:
        a = q.popleft()
        for b in g.out_n.get(a, ()):
            if b in cset and b not in seen:
                seen.add(b)
                q.append(b)
    seen.discard(v)
    return list(seen)


def analyze(kind: str, sid: int, top: int = 200):
    """Full connectivity analysis of a substation / feeder / DTC."""
    g = get()
    S = scope_nodes(g, kind, sid)
    comps = _components(g, S)
    endpoints, junctions, isolated, cut_points, bridges, components = [], [], [], [], [], []
    no_incoming, no_outgoing, reversed_edges = [], [], []
    for ci, comp in enumerate(comps):
        cset = set(comp)
        root, root_kind = _pick_root(g, comp, kind, sid)
        if len(comp) == 1:
            a = comp[0]
            # Parent wiring is evidence for the orphan check, never a synthetic graph edge.
            if g.nodes[a].get("connected_parent"):
                continue
            if g.nodes[a]["pole_id"] is not None or g.nodes[a]["dtc_master"]:      # substation records never carry connections
                isolated.append(brief(g, a, reason="no connections within the selected network"))
                if g.nodes[a]["pole_id"] is not None:
                    no_outgoing.append(brief(g, a, incoming=0))
            continue
        assumed = root is None
        if assumed:                         # no recorded source in this section: use its best-connected HT asset (stated as an assumption)
            root = max(comp, key=lambda a: (g.nodes[a]["kind"] in ("HT", "HT+LT"), len(g.adj[a]), -a))
        order, parent, disc, low, size = _tarjan(g, cset, root)
        comp_info = {"index": ci, "size": len(comp), "has_source": not assumed, "root": brief(g, root), "root_basis": root_kind or "assumed (no source recorded)",
                     "types": _type_counts(g, comp)}
        pts = [(g.nodes[a]["lat"], g.nodes[a]["lon"]) for a in comp if g.nodes[a]["lat"] is not None]
        if pts:
            comp_info["center"] = [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]
        comp_info["sample"] = [brief(g, a) for a in comp[:5]]
        components.append(comp_info)
        for a in comp:
            deg = len(g.adj[a] & cset)
            if deg == 1 and a != root:
                endpoints.append(brief(g, a, degree=1))
            elif deg >= 3:
                junctions.append(brief(g, a, degree=deg))
            if g.nodes[a]["pole_id"] is not None and not (g.out_n.get(a, set()) & cset):
                no_outgoing.append(brief(g, a, incoming=len(g.in_n.get(a, set()) & cset)))
            if a != root and not (g.in_n.get(a, set()) & cset) and _is_network_node(g.nodes[a]):
                no_incoming.append(brief(g, a, outgoing=len(g.out_n.get(a, set()) & cset)))
        # cut points: poles that split the line, i.e. with 2 or more recorded outgoing connections to different assets
        for v in comp:
            if g.nodes[v]["pole_id"] is None:
                continue
            outs = g.out_n.get(v, set()) & cset
            if len(outs) >= 2:
                below = _down_recorded(g, v, cset)
                cut_points.append(brief(g, v, outgoing=len(outs), affected=len(below), component=ci, _below=below))
        for v in order:
            kids = [u for u in g.adj[v] if u in cset and parent.get(u) == v]
            # bridge = tree edge (v, u) whose far side has no back edge above v
            for u in kids:
                if low[u] > disc[v]:
                    a, b = g.nodes[v], g.nodes[u]
                    bridges.append({"from": v, "to": u, "from_label": label(g, v), "to_label": label(g, u), "affected": size[u], "component": ci,
                                    "a": [a["lat"], a["lon"]] if a["lat"] is not None else None, "b": [b["lat"], b["lon"]] if b["lat"] is not None else None,
                                    "connection_ids": g.pairs[(min(u, v), max(u, v))]})
        # recorded direction against the flow from the root (only meaningful when the root is a real source/transformer)
        if not assumed:
            for cid, a, b, _ct, _kv in g.edges:
                if a in cset and b in cset and parent.get(a) == b:      # recorded child -> parent, i.e. towards the source
                    reversed_edges.append({"connection_id": cid, "from": a, "to": b, "from_label": label(g, a), "to_label": label(g, b)})
    dups = [{"pair": [a, b], "a_label": label(g, a), "b_label": label(g, b), "connection_ids": ids, "records": len(ids),
             "a": [g.nodes[a]["lat"], g.nodes[a]["lon"]], "b": [g.nodes[b]["lat"], g.nodes[b]["lon"]]}
            for (a, b), ids in g.pairs.items() if len(ids) > 1 and a in S and b in S]
    cross = cross_feeder(g, S) if kind != "dtc" else []
    cut_points.sort(key=lambda x: -x["affected"])
    for i, c in enumerate(cut_points):          # type breakdown only for the ones that are returned
        below = c.pop("_below")
        if i < top:
            c["affected_types"] = _type_counts(g, below)
    bridges.sort(key=lambda x: -x["affected"])
    main = components[0] if components else None
    sections = [c for c in components[1:]] + ([] if not main or main["has_source"] or kind == "dtc" else [])
    return {
        "scope": {"kind": kind, "id": sid},
        "summary": {
            "assets": len(S), "connections": sum(1 for (a, b) in g.pairs if a in S and b in S),
            "connection_records": sum(len(v) for (a, b), v in g.pairs.items() if a in S and b in S),
            "components": len(components), "isolated_assets": len(isolated), "endpoints": len(endpoints), "junctions": len(junctions),
            "cut_points": len(cut_points), "critical_cut_points": sum(1 for c in cut_points if c["affected"] >= CRITICAL), "bridges": len(bridges), "duplicate_connections": len(dups),
            "sections_without_source": sum(1 for c in components if not c["has_source"]) if kind != "dtc" else None,
            "no_incoming": len(no_incoming), "no_outgoing": len(no_outgoing), "reversed_direction": len(reversed_edges), "cross_feeder_links": len(cross),
        },
        "components": components[:top], "isolated": isolated[:top * 5], "endpoints": endpoints[:top * 5], "junctions": junctions[:top * 2],
        "cut_points": cut_points[:top], "bridges": bridges[:top], "duplicates": dups[:top], "no_incoming": no_incoming[:top * 2], "no_outgoing": no_outgoing[:top * 25],
        "reversed": reversed_edges[:top], "cross_feeder": cross[:top], "network_breaks": sections[:top],
        "notes": ["Connectivity comes only from non-deleted asset_connections records; nothing is inferred from distance.",
                  "Source = incoming feeder / busbar / power transformer / switchgear / circuit breaker recorded in the same connected section"
                  + (" (the transformer for a DTC)." if kind == "dtc" else "."),
                  "A section with no recorded source is analysed from its best-connected HT asset; its cut-point counts mean "
                  "'assets separated from the rest of that section'.",
                  "Cut point = pole with 2 or more recorded outgoing connections; 'affected' = assets reached downstream along recorded outgoing connections."],
    }


def cross_feeder(g: Graph, S: set):
    """Poles wired to poles/DTCs of another feeder, and poles touching two or more other feeders."""
    out = []
    for a in S:
        n = g.nodes[a]
        if n["pole_id"] is None or not n["feeder_id"]:
            continue
        others = {}
        for b in g.adj.get(a, ()):
            m = g.nodes[b]
            if (m["pole_id"] is not None or m["dtc_master"]) and m["feeder_id"] and m["feeder_id"] != n["feeder_id"]:
                others.setdefault(m["feeder_id"], []).append(b)
        if others:
            out.append(brief(g, a, own_feeder=n["feeder_id"], other_feeders=sorted(others), via=[label(g, x) for v in others.values() for x in v][:6],
                             multiple=len(others) >= 2))
    names = {r["id"]: r["name"] for r in db.records("SELECT id, name FROM feeders", limit=10000)}
    for x in out:
        x["own_feeder_name"] = names.get(x["own_feeder"])
        x["other_feeder_names"] = [names.get(f) for f in x["other_feeders"]]
    out.sort(key=lambda x: (not x["multiple"], x["asset_id"]))
    return out


# ------------------------------------------------------------------------------------------------ single asset
def _bfs(g, start, allowed=None, blocked=None):
    seen, q, parent = {start}, deque([start]), {start: None}
    while q:
        a = q.popleft()
        for b in g.adj.get(a, ()):
            if b in seen or (blocked is not None and b == blocked) or (allowed is not None and b not in allowed):
                continue
            seen.add(b)
            parent[b] = a
            q.append(b)
    return seen, parent


def trace(asset_id: int):
    """Shortest recorded path from the nearest source (substation side) to this asset, plus what it feeds."""
    g = get()
    if asset_id not in g.nodes:
        return None
    seen, parent = _bfs(g, asset_id)
    srcs = [a for a in seen if is_source(g, a)]
    path, src = [], None
    if srcs:
        # nearest source by hops
        dist = {}
        for a in srcs:
            k, x = 0, a
            while parent[x] is not None:
                x, k = parent[x], k + 1
            dist[a] = k
        src = min(srcs, key=lambda a: (dist[a], SOURCE_RANK[g.nodes[a]["type"]]))
        x = src
        while x is not None:
            path.append(brief(g, x))
            x = parent[x]
    down = downstream(asset_id, g=g, root=src)
    return {"asset": brief(g, asset_id), "source": brief(g, src) if src else None, "path": path, "hops": len(path) - 1 if path else None,
            "connected_assets": len(seen), "downstream": down,
            "neighbours": [brief(g, b, direction=("out" if b in g.out_n.get(asset_id, ()) else "") + ("in" if b in g.in_n.get(asset_id, ()) else ""),
                                 connection_ids=g.pairs[(min(asset_id, b), max(asset_id, b))]) for b in sorted(g.adj.get(asset_id, ()))],
            "note": None if src else "No source equipment (incoming feeder, busbar, power transformer, switchgear, breaker) is recorded in this "
                                     "asset's connected section, so the path to the substation cannot be traced from the records."}


def downstream(asset_id: int, g=None, root=None):
    """Assets that lose their recorded path to the source if this asset is removed."""
    g = g or get()
    if root is None:
        seen, _ = _bfs(g, asset_id)
        srcs = [a for a in seen if is_source(g, a)]
        if not srcs:
            return {"basis": "no source recorded", "count": None, "assets": []}
        root = min(srcs, key=lambda a: SOURCE_RANK[g.nodes[a]["type"]])
    if root == asset_id:
        seen, _ = _bfs(g, asset_id)
        lost = seen - {asset_id}
    else:
        before, _ = _bfs(g, root)
        after, _ = _bfs(g, root, blocked=asset_id)
        lost = before - after - {asset_id}
    lost = sorted(lost)
    return {"basis": f"from {label(g, root)}", "count": len(lost), "types": _type_counts(g, lost), "assets": [brief(g, a) for a in lost[:500]]}


def dtc_outgoing(dtc_id: int):
    """Outgoing LT circuits of a DTC: each recorded connection from the transformer to a non-HT asset starts a circuit;
    the circuit is everything reachable from there without going back through the transformer or onto HT poles."""
    g = get()
    t = next((a for a, n in g.nodes.items() if n["dtc_master"] == dtc_id), None)
    d = db.records("""SELECT m.id, m.dtc_name AS name, m.dtc_code AS code, m.no_of_lv_feeders, m.number_of_lt_circuits, f.name AS feeder
                      FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id WHERE m.id = :i""", {"i": dtc_id})
    if not d:
        return None
    d = d[0]
    out = {"dtc": d, "transformer_asset_id": t, "circuits": [], "ht_feed": [], "note": None}
    if t is None:
        out["note"] = "This DTC has no transformer asset, so no connection can be recorded on it."
        return out
    allowed = {a for a, n in g.nodes.items() if n["kind"] not in ("HT",)}
    for b in sorted(g.adj.get(t, ())):
        nb = g.nodes[b]
        if nb["kind"] in ("HT", "HT+LT") and b not in g.out_n.get(t, ()) or nb["kind"] == "HT":
            out["ht_feed"].append(brief(g, b, connection_ids=g.pairs[(min(t, b), max(t, b))]))
            continue
        seen, parent = _bfs(g, b, allowed=allowed, blocked=t)
        poles = [a for a in seen if g.nodes[a]["pole_id"] is not None]
        ends = [a for a in seen if len([x for x in g.adj[a] if x in seen or x == t]) == 1 and a != b]
        length = 0.0
        from .edits import haversine_m
        for a in seen:
            p = parent.get(a)
            if p is not None and g.nodes[a]["lat"] is not None and g.nodes[p]["lat"] is not None:
                length += haversine_m(g.nodes[a]["lat"], g.nodes[a]["lon"], g.nodes[p]["lat"], g.nodes[p]["lon"])
        first = g.nodes[b]
        if first["lat"] is not None and g.nodes[t]["lat"] is not None:
            length += haversine_m(first["lat"], first["lon"], g.nodes[t]["lat"], g.nodes[t]["lon"])
        out["circuits"].append({"first": brief(g, b, connection_ids=g.pairs[(min(t, b), max(t, b))]), "assets": len(seen), "poles": len(poles),
                                "end_poles": [brief(g, a) for a in ends][:50], "end_count": len(ends), "length_m": round(length, 1),
                                "recorded_direction": "outgoing" if b in g.out_n.get(t, ()) else "incoming (recorded towards the DTC)"})
    out["outgoing_count"] = len(out["circuits"])
    return out


# ------------------------------------------------------------------------------------------------ snapshots
def _scope_payload(g, kind, sid):
    S = scope_nodes(g, kind, sid)
    nodes = {str(a): [g.nodes[a]["lat"], g.nodes[a]["lon"], g.nodes[a]["type"], g.nodes[a]["nin"]] for a in S}
    edges = sorted([cid, a, b] for cid, a, b, _c, _k in g.edges if a in S and b in S)
    return nodes, edges


def snapshot(kind: str, sid: int, reason: str, conn=None, txn_id=None, g=None):
    from . import writedb
    g = g or get(fresh=True)
    nodes, edges = _scope_payload(g, kind, sid)
    sql = """INSERT INTO gis_audit.network_snapshot (scope_kind, scope_id, reason, txn_id, nodes, edges)
             VALUES (:k, :i, :r, CAST(:t AS uuid), CAST(:n AS jsonb), CAST(:e AS jsonb)) RETURNING id, created_at"""
    p = {"k": kind, "i": sid, "r": reason, "t": txn_id, "n": json.dumps(nodes), "e": json.dumps(edges)}
    if conn is not None:
        return writedb.records(sql, p, conn=conn)[0]
    with writedb.begin() as c:
        return writedb.records(sql, p, conn=c)[0]


def snapshot_affected(conn, asset_ids, reason, txn_id=None):
    """Before a change: snapshot every feeder the touched assets belong to (cheap; enables 'compare with previous version')."""
    ids = [a for a in asset_ids if a]
    if not ids:
        return
    g = get(fresh=True)
    feeders = {g.nodes[a]["feeder_id"] for a in ids if a in g.nodes and g.nodes[a]["feeder_id"]}
    for f in feeders:
        try:
            snapshot("feeder", f, reason, conn=conn, txn_id=txn_id, g=g)
        except Exception as e:      # a failed INSERT aborts the transaction, so the edit is rolled back with it
            log.warning("snapshot of feeder %s failed: %s", f, str(e)[:200])
            raise


def compare(kind: str, sid: int, snapshot_id: int | None = None):
    """Current network vs a stored snapshot (default: the latest snapshot that differs from now)."""
    from . import writedb
    from .edits import haversine_m
    g = get(fresh=True)
    nodes, edges = _scope_payload(g, kind, sid)
    if snapshot_id:
        snaps = writedb.records("SELECT * FROM gis_audit.network_snapshot WHERE id = :i AND scope_kind = :k AND scope_id = :s",
                                {"i": snapshot_id, "k": kind, "s": sid})
    else:
        snaps = writedb.records("SELECT * FROM gis_audit.network_snapshot WHERE scope_kind = :k AND scope_id = :s ORDER BY created_at DESC LIMIT 50",
                                {"k": kind, "s": sid})
    if not snaps:
        s = snapshot(kind, sid, "baseline (first comparison)", g=g)
        return {"baseline_created": True, "snapshot": {"id": s["id"], "created_at": s["created_at"]},
                "message": "No earlier version of this network was stored, so I saved the current one as the baseline. "
                           "Every confirmed edit also stores a version first; compare again after changes."}
    cur_e = {tuple(e) for e in edges}
    for s in snaps:
        old_e = {tuple(e) for e in s["edges"]}
        diff = _diff_nodes(s["nodes"], nodes, haversine_m)
        if old_e != cur_e or any(diff.values()) or snapshot_id:
            break
    else:
        s = snaps[-1]
        old_e = {tuple(e) for e in s["edges"]}
        diff = _diff_nodes(s["nodes"], nodes, haversine_m)
    lab = lambda a: label(g, int(a)) if int(a) in g.nodes else f"asset {a}"
    added = sorted(cur_e - old_e)
    removed = sorted(old_e - cur_e)
    changes = writedb.records("""SELECT t.txn_id, t.created_at, t.actor, t.op, t.summary, t.state FROM gis_audit.change_txn t
                                 WHERE t.last_event_at >= :since ORDER BY t.created_at""", {"since": s["created_at"]})
    return {"baseline_created": False, "snapshot": {"id": s["id"], "created_at": s["created_at"], "reason": s["reason"]},
            "summary": {"connections_added": len(added), "connections_removed": len(removed), "assets_added": len(diff["added"]),
                        "assets_removed": len(diff["removed"]), "assets_moved": len(diff["moved"])},
            "connections_added": [{"connection_id": c, "from": lab(a), "to": lab(b)} for c, a, b in added[:300]],
            "connections_removed": [{"connection_id": c, "from": lab(a), "to": lab(b)} for c, a, b in removed[:300]],
            "assets_added": [{"asset_id": int(a), "label": lab(a)} for a in diff["added"][:300]],
            "assets_removed": [{"asset_id": int(a), "label": f"{v[2]} {v[3]}"} for a, v in diff["removed"][:300]],
            "assets_moved": diff["moved"][:300], "changes_since": changes[:100]}


def _diff_nodes(old, new, hav):
    added = [a for a in new if a not in old]
    removed = [(a, old[a]) for a in old if a not in new]
    moved = []
    for a, v in new.items():
        o = old.get(a)
        if o and o[0] is not None and v[0] is not None and (abs(o[0] - v[0]) > 1e-8 or abs(o[1] - v[1]) > 1e-8):
            moved.append({"asset_id": int(a), "nin": v[3], "type": v[2], "before": [o[0], o[1]], "after": [v[0], v[1]],
                          "distance_m": round(hav(o[0], o[1], v[0], v[1]), 2)})
    return {"added": added, "removed": removed, "moved": moved}
