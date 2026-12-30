"""Connectivity, outgoing lines, gaps between HT poles and recorded loading. Read-only."""
from .. import db, graph
from ..edits import haversine_m
from . import queries
from .base import Agent
from .schemas import table

OVERLOAD_PCT = 80


class ElectricalAgent(Agent):
    key, name = "electrical", "Electrical Network Analysis Agent"
    role = "HT/LT hierarchy, disconnected poles, branching, missing links and recorded transformer loading."

    def do_connectivity(self, task, shared):
        a = graph.analyze(task.kind, task.scope_id or 0, 200)
        s = a["summary"]
        return self.result("connectivity",
                           f"{s['assets']:,} assets in {s['components']:,} connected section(s); {s['cut_points']:,} branching poles, "
                           f"{s['endpoints']:,} line ends, {s['duplicate_connections']:,} duplicate connections.",
                           facts={"isolated_assets": s["isolated_assets"], "components": s["components"]},
                           issues=s["duplicate_connections"] + s["cross_feeder_links"],
                           tables=[table("Branching poles", ["asset id", "asset", "outgoing", "assets downstream"],
                                         [[c["asset_id"], c["label"], c["outgoing"], c["affected"]] for c in a["cut_points"]],
                                         s["cut_points"] > len(a["cut_points"]))],
                           evidence=["recorded asset_connections only; nothing is inferred from distance"])

    def do_disconnected(self, task, shared):
        category = task.params.get("category")
        cols, rows, cut = queries.poles(task, category, orphan_only=True)
        return self.result("disconnected", f"{len(rows):,} {category + ' ' if category else ''}poles have no incoming and no outgoing connection.",
                           facts={"orphan": len(rows)}, issues=len(rows), tables=[table("Disconnected poles", cols, rows, cut)],
                           evidence=["no non-deleted asset_connections row names the pole, or its physical parent for a virtual pole"])

    def do_ht_gaps(self, task, shared):
        """HT poles with no HT neighbour, with the nearest other HT pole of the same feeder as a candidate to verify."""
        _, rows, _ = queries.poles(task, "HT")
        g = graph.get()
        ht = [r for r in rows if r[9] and r[10]]
        lone = [r for r in rows if not g.nodes.get(r[0], {}).get("connected_parent") and not any(g.nodes.get(b, {}).get("kind") in ("HT", "HT+LT") for b in g.adj.get(r[0], ()))]
        by_feeder = {}
        for r in ht:
            by_feeder.setdefault(r[7], []).append(r)
        out = []
        for r in lone[:500]:
            best = None
            if r[9] and r[10]:
                for o in by_feeder.get(r[7], []):
                    if o[0] != r[0]:
                        d = haversine_m(r[9], r[10], o[9], o[10])
                        if best is None or d < best[0]:
                            best = (d, o)
            out.append([r[0], r[1], r[7], best[1][0] if best else None, round(best[0], 1) if best else None])
        return self.result("ht_gaps", f"{len(lone):,} HT poles have no recorded connection to another HT pole.",
                           facts={"ht_gaps": len(lone)}, issues=len(lone), heuristic=True,
                           tables=[table("HT poles without an HT link", ["asset id", "NIN", "feeder", "nearest HT pole (candidate)", "distance m"], out, len(lone) > len(out))],
                           evidence=["asset_connections", "the candidate is only the closest pole and must be checked on site"])

    def do_loading(self, task, shared):
        cond = {"substation": "m.sub_station_id = :sid", "feeder": "m.feeder_id = :sid", "dtc": "m.id = :sid"}.get(task.kind, "TRUE")
        rows = db.records(f"""SELECT m.id, m.dtc_name, m.dtc_code, m.capacity::text AS capacity, m.total_connected_load::text AS load,
                                     m.dtc_loading::text AS loading FROM distribution_transformer_master m
                              WHERE m.is_delete = 0 AND {cond} ORDER BY m.id""", {"sid": task.scope_id} if task.kind != "all" else {}, limit=20000)

        def num(v):
            try:
                return float(str(v).strip().rstrip("%"))
            except ValueError:
                return None

        recorded = [r for r in rows if num(r["loading"]) is not None]
        if not recorded:
            return self.result("loading", f"None of the {len(rows):,} DTCs here has a recorded loading value, so overload cannot be assessed.",
                               status="skipped")
        high = [r for r in recorded if num(r["loading"]) >= OVERLOAD_PCT]
        over_connected = sum(1 for r in rows if num(r["load"]) and num(r["capacity"]) and num(r["load"]) > num(r["capacity"]))
        same = len(recorded) > 10 and len({num(r["loading"]) for r in recorded}) == 1
        note = f" Every one is {num(recorded[0]['loading']):g}%, which looks like a default rather than real loading." if same else ""
        return self.result("loading", f"Loading is recorded for {len(recorded):,} of {len(rows):,} DTCs; {len(high):,} show {OVERLOAD_PCT}% or more. "
                                      f"{over_connected:,} have connected load above their rating. These are stored values, not measurements." + note,
                           facts={"overloaded": len(high)}, issues=len(high), heuristic=True,
                           tables=[table(f"DTCs with recorded loading of {OVERLOAD_PCT}% or more", ["dtc id", "DTC", "code", "capacity kVA", "connected load", "loading %"],
                                         [[r["id"], r["dtc_name"], r["dtc_code"], r["capacity"], r["load"], r["loading"]] for r in high])],
                           evidence=["distribution_transformer_master.dtc_loading, total_connected_load, capacity"])
