"""Explains one pole with the records behind the explanation. Read-only."""
from .. import db, graph, network as net
from ..edits import haversine_m
from . import queries
from .base import Agent
from .schemas import table


class TroubleshootingAgent(Agent):
    key, name = "troubleshooting", "Network Troubleshooting Agent"
    role = "Why a pole is disconnected, where it belongs and what it connects to."

    def do_explain_pole(self, task, shared):
        rows = db.records(f"""SELECT a.id, COALESCE(p.nin, a.nin) AS nin, {net.KIND} AS kind, a.latitude::float8 AS lat, a.longitude::float8 AS lon,
                {net.CONNECTION_ASSET} AS wired_on, ss.name AS substation, f.name AS feeder, COALESCE(m.feeder_id, s.feeder_id) AS fid, s.substation_id AS sid, m.dtc_name, m.dtc_code
                {queries.POLES} WHERE a.id = :a""", {"a": task.pole_id})
        if not rows:
            return self.result("explain_pole", f"No active pole with asset id {task.pole_id}.", status="skipped")
        p = rows[0]
        links = db.records("""SELECT c.id, c.from_asset_id AS f, c.to_asset_id AS t, c.connection_type, c."isDelete" AS deleted
                              FROM asset_connections c WHERE :a IN (c.from_asset_id, c.to_asset_id) ORDER BY c.id""", {"a": task.pole_id})
        live = [c for c in links if not c["deleted"]]
        g = graph.get()
        label = lambda x: graph.label(g, x) if x in g.nodes else f"asset {x} (deleted)"
        out = [c for c in live if c["f"] == task.pole_id]
        inc = [c for c in live if c["t"] == task.pole_id]
        lines = [f"**{p['nin'] or 'Pole'}** (asset {p['id']}, {p['kind']})",
                 f"Feeder: **{p['feeder'] or 'not recorded'}** · substation: {p['substation'] or 'not recorded'}"
                 + (f" · DTC: **{p['dtc_name']}** ({p['dtc_code']})" if p["dtc_name"] else " · no DTC assigned"),
                 f"Connections: **{len(out)} outgoing**, {len(inc)} incoming."]
        shared_wiring = not live and p["wired_on"] != p["id"]
        if shared_wiring:
            lines.append(f"**It is not disconnected:** this is a virtual pole on physical pole asset {p['wired_on']}, which is connected. "
                         "The virtual record has no connection rows of its own.")
        elif not live:
            lines.append("**Why it is disconnected:** no active connection record names this pole, in either direction."
                         + (f" {len(links)} deleted record(s) exist." if links else " There is no deleted record either, so none was ever stored."))
            if p["lat"] and p["lon"]:
                _, others, _ = queries.poles(type(task)(message="", kind="feeder", scope_id=p["fid"]) if p["fid"] else task)
                near = sorted((haversine_m(p["lat"], p["lon"], o[9], o[10]), o[0], o[1]) for o in others
                              if o[0] != p["id"] and o[9] and o[10] and o[11])[:3]
                if near:
                    lines.append("Nearest connected poles on the same feeder (candidates to check, not recorded links): "
                                 + ", ".join(f"asset {i} at {d:.0f} m" for d, i, _ in near) + ".")
        rows_ = [["outgoing", c["id"], c["t"], label(c["t"]), c["connection_type"]] for c in out] + \
                [["incoming", c["id"], c["f"], label(c["f"]), c["connection_type"]] for c in inc]
        view = {"substation_id": p["sid"], "focus_asset_id": p["id"], "name": p["nin"]} if p["sid"] else None
        return self.result("explain_pole", "\n".join(lines), facts={"outgoing": len(out), "incoming": len(inc), "pole": p["id"]},
                           issues=0 if live or shared_wiring else 1, map=view,
                           tables=[table("Connections", ["direction", "connection id", "asset id", "asset", "type"], rows_)] if rows_ else [],
                           evidence=[f"asset_connections rows: {', '.join(str(c['id']) for c in links) or 'none'}", "pole_asset, sites and feeders"])

    def do_feeder_check(self, task, shared):
        """Poles wired into another feeder than the one they are assigned to."""
        g = graph.get()
        items = graph.cross_feeder(g, graph.scope_nodes(g, task.kind, task.scope_id or 0))
        return self.result("feeder_check", f"{len(items):,} poles are wired to assets of another feeder; these assignments are worth checking.",
                           facts={"cross_feeder": len(items)}, issues=len(items), heuristic=True,
                           tables=[table("Possible wrong feeder", ["asset id", "asset", "assigned feeder", "connected feeders"],
                                         [[x["asset_id"], x["label"], x["own_feeder_name"], ", ".join(str(n) for n in x["other_feeder_names"])] for x in items[:500]],
                                         len(items) > 500)],
                           evidence=["asset_connections compared with each pole's feeder"])
