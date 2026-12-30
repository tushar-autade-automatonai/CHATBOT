"""Positions, spans, vegetation and map highlighting. Read-only."""
from .. import db, gis_analysis
from ..dq import engine
from .base import Agent
from .schemas import table


class GisAgent(Agent):
    key, name = "gis", "GIS & Network Intelligence Agent"
    role = "Coordinates, misplaced assets, long spans, vegetation and the map view."

    def do_coordinates(self, task, shared):
        a = gis_analysis.anomalies(task.kind, task.scope_id, limit=500)
        wrong = [f for f in engine.summary({task.kind: task.scope_id} if task.kind in ("substation", "feeder") else {},
                                           table=["assets", "pole_asset", "sites"], category="geo")["findings"]]
        bad = sum(f["count"] for f in wrong)
        sus = a["suspicious_gps"]
        return self.result("coordinates", f"{bad:,} impossible coordinates (zero, swapped or outside the service area) and "
                                          f"{sus['count']:,} positions that look suspicious.",
                           facts={"invalid_gps": bad, "suspicious_gps": sus["count"]}, issues=bad + sus["count"], heuristic=True,
                           tables=[table("Suspicious positions", ["asset id", "asset", "lat", "lon", "why"],
                                         [[x["asset_id"], x["label"], x["lat"], x["lon"], "; ".join(x["reasons"])] for x in sus["items"]],
                                         sus["count"] > len(sus["items"]))],
                           evidence=["assets coordinates against the service-area box", "distance from the other poles of the same feeder"])

    def do_spans(self, task, shared):
        a = gis_analysis.anomalies(task.kind, task.scope_id, limit=500)
        long = a["long_spans"]
        return self.result("spans", f"{long['count']:,} recorded connections are longer than the span limit "
                                    f"(HT {a['thresholds']['span_max_ht_m']:g} m, LT {a['thresholds']['span_max_lt_m']:g} m), "
                                    "which can mean a wrong position or a skipped pole.",
                           facts={"long_spans": long["count"]}, issues=long["count"], heuristic=True,
                           tables=[table("Long spans", ["connection", "from", "to", "class"],
                                         [[x["connection_id"], x["from"], x["to"], x["class"]] for x in long["items"]],
                                         long["count"] > len(long["items"]))],
                           evidence=["straight-line distance between connected assets; pole records hold no survey timestamps to order them"])

    def do_trees(self, task, shared):
        e = gis_analysis.encroachment(task.kind, task.scope_id, limit=500)
        flagged = e["survey_flagged_poles"]["count"]
        near = e["spans_through_vegetation"]["count"]
        return self.result("trees", f"{flagged:,} poles are flagged for tree encroachment by the field survey; "
                                    f"{near:,} spans cross mapped vegetation.",
                           facts={"tree_poles": flagged, "tree_spans": near}, issues=flagged + near, heuristic=bool(near),
                           evidence=["pole_asset.tree_encroachment", "imported vegetation layer, when loaded"])

    def do_map(self, task, shared):
        if task.kind == "all":
            return self.result("map", "Name a substation, feeder or DTC to show this on the map.", status="skipped")
        column = {"substation": None, "feeder": "SELECT sub_station_id FROM feeders WHERE id = :i",
                  "dtc": "SELECT sub_station_id FROM distribution_transformer_master WHERE id = :i"}[task.kind]
        sub = task.scope_id if column is None else db.scalar(column, {"i": task.scope_id})
        view = {"substation_id": sub, "feeder_id": task.scope_id if task.kind == "feeder" else None,
                "dtc_id": task.scope_id if task.kind == "dtc" else None, "name": task.scope_name,
                "analysis": {"type": "connectivity", "show": "isolated", "kind": task.kind, "id": task.scope_id, "pole_kind": task.params.get("category") or ""}}
        return self.result("map", "Map view prepared with disconnected poles highlighted.", map=view, evidence=["existing GIS map"])
