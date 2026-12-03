"""MSEDCL Electrical Network Data Assistant - FastAPI backend.

Run:  venv/bin/uvicorn backend.main:app --port 8000
"""
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import assistant, config, db, geo, network as net, reports

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("msedcl")

app = FastAPI(title="MSEDCL Network Data Assistant", version="2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=64)


@app.exception_handler(Exception)
async def unhandled(_, exc):
    # never leak connection strings / stack traces to the browser
    log.exception("unhandled error")
    from fastapi.responses import JSONResponse
    return JSONResponse({"detail": "Internal error while querying the database."}, status_code=500)


@app.get("/api/health")
def health():
    try:
        db.scalar("SELECT 1")
        ok = True
    except Exception:
        ok = False
    return {"status": "ok" if ok else "degraded", "database": "connected" if ok else "unreachable",
            "mode": "llm" if config.LLM_ENABLED else "rules"}          # booleans only, no credentials


@app.post("/api/chat")
def chat(body: ChatIn):
    return assistant.answer(body.message, body.session_id)


def _filters(region, zone, circle, division, sub_division, bu, substation, feeder):
    return reports.clean(dict(region=region, zone=zone, circle=circle, division=division, sub_division=sub_division,
                              bu=bu, substation=substation, feeder=feeder))


@app.get("/api/dashboard")
def dashboard(region: int | None = None, zone: int | None = None, circle: int | None = None, division: int | None = None,
              sub_division: int | None = None, bu: str | None = Query(None, max_length=30), substation: int | None = None, feeder: int | None = None):
    f = _filters(region, zone, circle, division, sub_division, bu, substation, feeder)
    return reports.dashboard(f) if f else net.dashboard()


@app.get("/api/filters")
def filter_options(region: int | None = None, zone: int | None = None, circle: int | None = None, division: int | None = None,
                   sub_division: int | None = None, bu: str | None = Query(None, max_length=30), substation: int | None = None, feeder: int | None = None):
    return reports.options(_filters(region, zone, circle, division, sub_division, bu, substation, feeder))


@app.get("/api/report")
def report(format: str = Query("xlsx", pattern="^(xlsx|pdf)$"), include_poles: bool = False,
           region: int | None = None, zone: int | None = None, circle: int | None = None, division: int | None = None,
           sub_division: int | None = None, bu: str | None = Query(None, max_length=30), substation: int | None = None, feeder: int | None = None):
    f = _filters(region, zone, circle, division, sub_division, bu, substation, feeder)
    if format == "xlsx":
        body, mime = reports.to_xlsx(f, include_poles), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        body, mime = reports.to_pdf(f, include_poles), "application/pdf"
    return Response(body, media_type=mime, headers={"Content-Disposition": f'attachment; filename="msedcl_network_report.{format}"'})


@app.get("/api/map")
def map_view(substation_id: int | None = Query(None, ge=1), feeder_id: int | None = Query(None, ge=1), dtc_id: int | None = Query(None, ge=1)):
    data = geo.map_data(substation_id, feeder_id, dtc_id)
    if data is None:
        raise HTTPException(404, "Pass a valid substation_id, feeder_id or dtc_id.")
    return data


@app.get("/api/network/substations")
def substations(q: str = Query("", max_length=80), limit: int = Query(25, ge=1, le=100)):
    return net.list_substations(q.strip(), limit, with_network_only=not q.strip())


@app.get("/api/network/substation/{sid}/tree")
def tree(sid: int):
    t = net.substation_tree(sid)
    if not t:
        raise HTTPException(404, "Substation not found")
    return t


@app.get("/api/network/substation/{sid}/issues")
def issues(sid: int):
    r = net.substation_issues(sid)
    if not r:
        raise HTTPException(404, "Substation not found")
    return r


@app.get("/api/network/dtc/{did}")
def dtc(did: int, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500), kind: str | None = Query(None, pattern="^(HT|LT|HT\\+LT|UNSPECIFIED)$")):
    d = net.dtc_detail(did, page, page_size, kind)
    if not d:
        raise HTTPException(404, "DTC not found")
    return d


@app.get("/api/network/dtc/{did}/trace")
def dtc_trace(did: int):
    return net.dtc_trace(did)


@app.get("/api/network/feeder/{fid}/poles")
def feeder_poles(fid: int, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500)):
    return net.feeder_direct_poles(fid, page, page_size)


# ---- serve the built React app (frontend/dist) from the same origin when present
DIST = config.ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
