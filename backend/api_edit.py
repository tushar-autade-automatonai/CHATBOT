"""HTTP API for authentication, asset details, audited edits (preview -> confirm), undo/redo/history,
network/GIS analysis and CSV/Excel export. Every write goes through backend/edits.py."""
import csv
import io
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import auth, db, edits, gis_analysis, graph, network as net, topology, validation, writedb

router = APIRouter()
SCOPE = "^(all|substation|feeder|dtc)$"


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except edits.BadValue as e:
        raise HTTPException(422, str(e))
    except writedb.EditingUnavailable as e:
        raise HTTPException(503, str(e))


# ------------------------------------------------------------------------------------------------ auth
class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


@router.post("/api/auth/login")
def login(body: LoginIn):
    return _guard(auth.login, body.username, body.password)


@router.get("/api/auth/me")
def me(user: dict = Depends(auth.current_user)):
    return user


# ------------------------------------------------------------------------------------------------ asset details
def _row(table, where, params):
    cols = db.query(f"SELECT * FROM {table} WHERE {where} LIMIT 1", params, 1)
    if not cols[1]:
        return None
    out = {}
    for c, v in zip(cols[0], cols[1][0]):
        if c in ("geom", "boundary", "path", "from_tap_point", "to_tap_point", "tiles_data"):
            continue
        out[c] = v
    return out


@router.get("/api/asset/{asset_id}")
def asset_detail(asset_id: int):
    a = _row("assets", "id = :i", {"i": asset_id})
    if not a:
        raise HTTPException(404, "No such asset.")
    g = graph.get()
    out = {"asset": a, "pole": _row("pole_asset", "asset_id = :i", {"i": asset_id}), "site": None, "dtc": None, "connections": []}
    if a.get("site_id"):
        out["site"] = db.records("""SELECT s.id, s.latitude, s.longitude, s.substation_id, ss.name AS substation, s.feeder_id, f.name AS feeder,
                                           s.dtc_id, COALESCE(m.dtc_name, m.display_name) AS dtc, m.dtc_code, m.feeder_id AS dtc_feeder_id,
                                           s."isDelete" AS deleted, (SELECT count(*) FROM assets x WHERE x.site_id = s.id AND x."isDelete" IS NOT TRUE) AS assets_on_site
                                    FROM sites s LEFT JOIN sub_stations ss ON ss.id = s.substation_id LEFT JOIN feeders f ON f.id = s.feeder_id
                                    LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id WHERE s.id = :s""", {"s": a["site_id"]})[0]
    n = g.nodes.get(asset_id)
    if n and n.get("dtc_master"):
        out["dtc"] = _row("distribution_transformer_master", "id = :i", {"i": n["dtc_master"]})
    for c in db.records("""SELECT c.id, c.from_asset_id, c.to_asset_id, c.connection_type, c.voltage_level, c.connection_status, c."isDelete" AS deleted
                           FROM asset_connections c WHERE c.from_asset_id = :a OR c.to_asset_id = :a ORDER BY c.id""", {"a": asset_id}, limit=500):
        other = c["to_asset_id"] if c["from_asset_id"] == asset_id else c["from_asset_id"]
        o = g.nodes.get(other)
        out["connections"].append({**c, "direction": "outgoing" if c["from_asset_id"] == asset_id else "incoming", "other": other,
                                   "other_label": graph.label(g, other) if o else f"asset {other} (deleted)",
                                   "other_lat": o["lat"] if o else None, "other_lon": o["lon"] if o else None})
    out["label"] = graph.label(g, asset_id) if n else a.get("nin")
    out["kind"] = n["kind"] if n else None
    out["editable"] = {"pole_asset": edits.attribute_columns("pole_asset") if out["pole"] else [],
                       "distribution_transformer_master": edits.attribute_columns("distribution_transformer_master") if out["dtc"] else []}
    try:
        out["history"] = edits.history(asset_id=asset_id, limit=10)
    except Exception:
        out["history"] = None
    return out


@router.get("/api/asset-fields/{table}")
def asset_fields(table: str):
    if table not in ("pole_asset", "distribution_transformer_master"):
        raise HTTPException(404, "Unknown table")
    cols = edits.columns()[table]
    return [{"field": c, "type": cols[c], "values": edits.domain(table, c)} for c in edits.attribute_columns(table)]


# ------------------------------------------------------------------------------------------------ edits
@router.get("/api/analysis/topology")
def check_topology(source: int, target: int, relation: str = Query("connection", pattern="^(connection|parent)$")):
    """Read-only preflight. For parent relations the source is the proposed parent."""
    error = topology.check_pair(graph.get(fresh=True), source, target, relation)
    return {"blocked": bool(error), "reason": error}


class PreviewIn(BaseModel):
    op: str = Field(pattern="^(move_asset|set_attribute|bulk_set_attribute|map_dtc_feeder|map_pole|remove_connection)$")
    asset_id: int | None = None
    lat: float | None = None
    lon: float | None = None
    kind: str | None = Field(default=None, pattern="^(pole|dtc|substation|feeder)$")
    target_id: int | None = None
    fields: dict[str, str | float | int | bool | None] | None = None
    scope_kind: str | None = Field(default=None, pattern="^(substation|feeder|dtc)$")
    scope_id: int | None = None
    field: str | None = Field(default=None, max_length=64)
    value: str | float | int | bool | None = None
    pole_kind: str | None = Field(default=None, pattern="^(HT|LT)$")
    only_if: str | None = Field(default=None, max_length=100)
    dtc_id: int | None = None
    feeder_id: int | None = None
    connection_ids: list[int] | None = Field(default=None, max_length=5000)
    reason: str | None = Field(default=None, max_length=300)
    note: str | None = Field(default=None, max_length=500)


@router.post("/api/edit/preview")
def preview(body: PreviewIn, user: dict = Depends(auth.current_user)):
    req = body.note or f"API {body.op}"
    kw = {"request_text": req, "source": "map" if body.op == "move_asset" else "api", "user": user}
    if body.op == "move_asset":
        if body.asset_id is None or body.lat is None or body.lon is None:
            raise HTTPException(422, "asset_id, lat and lon are required.")
        return _guard(edits.plan_move, body.asset_id, body.lat, body.lon, **kw)
    if body.op == "set_attribute":
        if not (body.kind and body.target_id and body.fields):
            raise HTTPException(422, "kind, target_id and fields are required.")
        return _guard(edits.plan_set_attribute, body.kind, body.target_id, body.fields, **kw)
    if body.op == "bulk_set_attribute":
        if not (body.scope_kind and body.scope_id and body.field):
            raise HTTPException(422, "scope_kind, scope_id and field are required.")
        name = {"substation": "SELECT name FROM sub_stations WHERE id = :i", "feeder": "SELECT name FROM feeders WHERE id = :i",
                "dtc": "SELECT dtc_name FROM distribution_transformer_master WHERE id = :i"}[body.scope_kind]
        return _guard(edits.plan_bulk_set, body.scope_kind, body.scope_id, db.scalar(name, {"i": body.scope_id}) or body.scope_id,
                      body.field, body.value, body.pole_kind, body.only_if, **kw)
    if body.op == "map_dtc_feeder":
        if not (body.dtc_id and body.feeder_id):
            raise HTTPException(422, "dtc_id and feeder_id are required.")
        return _guard(edits.plan_map_dtc_feeder, body.dtc_id, body.feeder_id, **kw)
    if body.op == "map_pole":
        if not body.asset_id or not (body.dtc_id or body.feeder_id):
            raise HTTPException(422, "asset_id and dtc_id or feeder_id are required.")
        return _guard(edits.plan_map_pole, body.asset_id, dtc_id=body.dtc_id, feeder_id=body.feeder_id, **kw)
    if not body.connection_ids:
        raise HTTPException(422, "connection_ids are required.")
    return _guard(edits.plan_remove_connections, body.connection_ids, body.reason or "removed via API", **kw)


class PendingIn(BaseModel):
    pending_id: str = Field(min_length=8, max_length=64)


@router.post("/api/edit/confirm")
def confirm(body: PendingIn, user: dict = Depends(auth.current_user)):
    return _guard(edits.confirm, body.pending_id, user)


@router.post("/api/edit/cancel")
def cancel(body: PendingIn):
    return {"cancelled": edits.cancel(body.pending_id)}


class FlipIn(BaseModel):
    txn_id: str | None = Field(default=None, max_length=40)       # omitted = your last change
    force: bool = False


@router.post("/api/edit/undo")
def undo(body: FlipIn, user: dict = Depends(auth.current_user)):
    return _guard(edits.undo, body.txn_id or "last", user, body.force)


@router.post("/api/edit/redo")
def redo(body: FlipIn, user: dict = Depends(auth.current_user)):
    return _guard(edits.redo, body.txn_id or "last", user, body.force)


@router.get("/api/edit/history")
def history(asset_id: int | None = None, nin: str | None = Query(None, max_length=120), actor: str | None = Query(None, max_length=64),
            txn_id: str | None = Query(None, max_length=40), limit: int = Query(50, ge=1, le=500)):
    return {"changes": _guard(edits.history, asset_id, nin, actor, txn_id, limit)}


@router.get("/api/edit/report")
def change_report(format: str = Query("xlsx", pattern="^(xlsx|csv)$"), asset_id: int | None = None, txn_id: str | None = Query(None, max_length=40),
                  actor: str | None = Query(None, max_length=64), limit: int = Query(500, ge=1, le=5000)):
    cols, rows = edits.change_rows(_guard(edits.history, asset_id, None, actor, txn_id, limit))
    return _export(cols, rows, format, "before_after_changes")


# ------------------------------------------------------------------------------------------------ analysis
@router.get("/api/analysis/connectivity")
def connectivity(kind: str = Query(..., pattern=SCOPE), id: int | None = None, top: int = Query(200, ge=1, le=2000)):
    return graph.analyze(kind, id or 0, top)


@router.get("/api/analysis/trace/{asset_id}")
def trace(asset_id: int):
    r = graph.trace(asset_id)
    if not r:
        raise HTTPException(404, "Asset is not in the live network.")
    return r


@router.get("/api/analysis/dtc/{dtc_id}/outgoing")
def dtc_outgoing(dtc_id: int):
    r = graph.dtc_outgoing(dtc_id)
    if not r:
        raise HTTPException(404, "No such DTC.")
    return r


@router.get("/api/analysis/validation")
def validate(kind: str = Query("all", pattern=SCOPE), id: int | None = None, sample: int = Query(100, ge=0, le=2000)):
    return validation.validate(kind, id, sample)


@router.get("/api/analysis/scores")
def scores():
    return {"substations": validation.substation_scores()}


@router.get("/api/analysis/feeder/{fid}/health")
def feeder_health(fid: int):
    return validation.feeder_health(fid)


@router.get("/api/analysis/gis")
def gis(topic: str = Query(..., pattern="^(trees|proximity|anomalies)$"), kind: str = Query("all", pattern=SCOPE), id: int | None = None,
        ht_m: float | None = Query(None, ge=0, le=100), lt_m: float | None = Query(None, ge=0, le=100),
        building_m: float | None = Query(None, ge=0, le=100), road_m: float | None = Query(None, ge=0, le=100),
        limit: int = Query(500, ge=1, le=5000)):
    if topic == "trees":
        return gis_analysis.encroachment(kind, id, ht_m, lt_m, limit=limit)
    if topic == "proximity":
        return gis_analysis.proximity(kind, id, building_m, road_m, limit=limit)
    return gis_analysis.anomalies(kind, id, limit=limit)


@router.get("/api/analysis/gis/report")
def gis_report(topic: str = Query("trees", pattern="^(trees|proximity|anomalies)$"), kind: str = Query("all", pattern=SCOPE), id: int | None = None,
               format: str = Query("xlsx", pattern="^(xlsx|csv)$"), ht_m: float | None = None, lt_m: float | None = None):
    r = gis(topic, kind, id, ht_m, lt_m, None, None, 100000)
    rows = []
    for section, v in r.items():
        if not isinstance(v, dict) or "basis" not in v:
            continue
        for it in v.get("items") or v.get("poles") or []:
            rows.append([section, v["basis"], it.get("asset_id") or it.get("connection_id"), it.get("label") or it.get("nin") or f"{it.get('from')} → {it.get('to')}",
                         it.get("clearance_m") or it.get("distance_m") or it.get("length_m") or it.get("length_inside_m"),
                         (it.get("a") or [None])[0] if isinstance(it.get("a"), list) else it.get("lat"),
                         (it.get("a") or [None, None])[1] if isinstance(it.get("a"), list) else it.get("lon"),
                         "; ".join(it.get("reasons", [])) or it.get("command") or it.get("area") or it.get("road")])
    return _export(["finding", "basis (database / gis)", "asset / connection id", "asset / span", "metres", "lat", "lon", "detail"], rows, format, f"{topic}_report")


@router.get("/api/analysis/distance")
def distance(a: int, b: int):
    r = gis_analysis.distance(a, b)
    if not r:
        raise HTTPException(404, "Both assets need coordinates.")
    return r


@router.get("/api/analysis/compare")
def compare(kind: str = Query(..., pattern="^(substation|feeder|dtc)$"), id: int = Query(...), snapshot_id: int | None = None):
    return _guard(graph.compare, kind, id, snapshot_id)


class SnapIn(BaseModel):
    kind: str = Field(pattern="^(substation|feeder|dtc)$")
    id: int


@router.post("/api/analysis/snapshot")
def snapshot(body: SnapIn, user: dict = Depends(auth.current_user)):
    auth.require(user, "editor")
    return _guard(graph.snapshot, body.kind, body.id, f"saved by {user['username']}")


# ------------------------------------------------------------------------------------------------ export
class ExportIn(BaseModel):
    columns: list[str] = Field(max_length=100)
    rows: list[list] = Field(max_length=100000)
    format: str = Field(default="xlsx", pattern="^(xlsx|csv)$")
    title: str = Field(default="export", max_length=60)


@router.post("/api/export")
def export(body: ExportIn):
    return _export(body.columns, body.rows, body.format, body.title)


def _cell(v):
    if isinstance(v, (dict, list)):
        return str(v)
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") and not re.fullmatch(r"-?\d+(\.\d+)?", v):
        return "'" + v                      # neutralise spreadsheet formulas
    return v


def _export(columns, rows, fmt, title):
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", title)[:60] or "export"
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(columns)
        w.writerows([[_cell(v) for v in r] for r in rows])
        return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = name[:31]
    ws.append(list(columns))
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([_cell(v) for v in r])
    for i, col in enumerate(ws.columns, 1):
        ws.column_dimensions[col[0].column_letter].width = min(60, max(10, *(len(str(c.value or "")) for c in list(col)[:200])) + 2)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
