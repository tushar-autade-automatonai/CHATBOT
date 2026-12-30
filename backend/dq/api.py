"""Read-only data-quality endpoints, plus upload of a new Excel data model."""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from .. import auth
from . import engine, model

router = APIRouter(prefix="/api/dq")
MAX_UPLOAD = 10 * 1024 * 1024
EXPORT_ROWS = 20000


def filters(region: int | None = None, zone: int | None = None, circle: int | None = None, division: int | None = None,
            sub_division: int | None = None, bu: str | None = Query(None, max_length=30), substation: int | None = None,
            feeder: int | None = None):
    return {k: v for k, v in locals().items() if v not in (None, "")}


def _need_model():
    if not model.model_path():
        raise HTTPException(503, "No Excel data model found. Set DATA_MODEL_XLSX or upload one.")


@router.get("/summary")
def summary(f: dict = Depends(filters), table: str | None = None, column: str | None = None, category: str | None = None,
            severity: str | None = None):
    _need_model()
    return engine.summary(f, table, column, category, severity)


@router.get("/options")
def options():
    _need_model()
    return engine.filter_options()


@router.get("/records")
def records(rule_id: str = Query(..., max_length=200), f: dict = Depends(filters), page: int = Query(1, ge=1),
            page_size: int = Query(50, ge=1, le=500)):
    out = engine.records(rule_id, f, page, page_size)
    if out is None:
        raise HTTPException(404, "No such rule.")
    return out


@router.get("/record")
def record(table: str = Query(..., max_length=80), id: int = Query(..., ge=0)):
    out = engine.record_detail(table, id)
    if out is None:
        raise HTTPException(404, "No such record.")
    return out


@router.get("/attributes")
def attributes(table: str = Query(..., max_length=80), f: dict = Depends(filters)):
    out = engine.attributes(table, f)
    if out is None:
        raise HTTPException(404, "No such table.")
    return out


@router.get("/gap")
def gap():
    _need_model()
    return engine.schema_gap()


@router.get("/export")
def export(rule_id: str = Query(..., max_length=200), f: dict = Depends(filters)):
    out = engine.records(rule_id, f, 1, EXPORT_ROWS)
    if out is None:
        raise HTTPException(404, "No such rule.")
    keys = ["table", "attribute", "record_id", "record", "substation", "feeder", "value", "expected", "error_type", "severity", "reason", "source", "suggestion"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(keys)
    for row in out["rows"]:
        cells = ["" if row.get(k) is None else str(row.get(k)) for k in keys]
        w.writerow(["'" + c if c[:1] in "=+-@" and not c.lstrip("-+").replace(".", "").isdigit() else c for c in cells])   # no spreadsheet formulas
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="data_quality.csv"'})


@router.post("/model")
async def upload(request: Request, user: dict = Depends(auth.current_user)):
    """Body is the .xlsx file itself. It replaces the data model only if it parses."""
    auth.require(user, "admin")
    body = await request.body()
    if not body or len(body) > MAX_UPLOAD:
        raise HTTPException(413, "Send an .xlsx file of at most 10 MB.")
    model.UPLOADED.parent.mkdir(parents=True, exist_ok=True)
    tmp = model.UPLOADED.with_suffix(".tmp.xlsx")
    tmp.write_bytes(body)
    try:
        attrs = model.parse_workbook(tmp)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, "That file is not a data model workbook (needs an 'Attribute/Field Name' column).")
    tmp.replace(model.UPLOADED)
    engine.clear()
    return {"attributes": len(attrs), "sheets": len({a['sheet'] for a in attrs})}
