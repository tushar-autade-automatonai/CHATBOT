"""Hierarchy filters, filtered dashboard numbers and Excel / PDF report generation (all figures come from live queries)."""
import datetime as dt
import io

from . import db, network as net

FILTERS = ("region", "zone", "circle", "division", "sub_division", "bu", "substation", "feeder")
_LIVE_POLE = 'p.asset_id NOT IN (SELECT id FROM assets WHERE "isDelete" IS TRUE)'


def clean(f: dict | None) -> dict:
    out = {}
    for k in FILTERS:
        v = (f or {}).get(k)
        if v not in (None, "", 0):
            out[k] = str(v) if k == "bu" else int(v)
    return out


def _ss_where(f: dict):
    """WHERE fragment over sub_stations alias `ss` + params."""
    w, p = ["ss.is_delete = 0"], {}
    for k, col in (("region", "region_id"), ("zone", "zone_id"), ("circle", "circle_id"), ("division", "division_id"),
                   ("sub_division", "sub_division_id"), ("substation", "id")):
        if k in f:
            w.append(f"ss.{col} = :{k}")
            p[k] = f[k]
    if "bu" in f:
        w.append("ss.sub_division_id IN (SELECT id FROM sub_divisions WHERE bu_code = :bu)")
        p["bu"] = f["bu"]
    if "feeder" in f:
        w.append("EXISTS (SELECT 1 FROM feeders ff WHERE ff.id = :feeder AND ff.sub_station_id = ss.id)")
        p["feeder"] = f["feeder"]
    return " AND ".join(w), p


def options(f: dict | None):
    """Cascading option lists: each level is limited by the selections made at the other levels."""
    f = clean(f)
    where, p = _ss_where({k: v for k, v in f.items() if k != "feeder"})
    out = {}
    for key, tbl, col in (("region", "regions", "region_id"), ("zone", "zones", "zone_id"), ("circle", "circles", "circle_id"),
                          ("division", "divisions", "division_id"), ("sub_division", "sub_divisions", "sub_division_id")):
        w2, p2 = _ss_where({k: v for k, v in f.items() if k != key})
        out[key] = db.records(f"""SELECT t.id, t.name FROM {tbl} t WHERE t.id IN (SELECT ss.{col} FROM sub_stations ss WHERE {w2})
                                  ORDER BY t.name""", p2, limit=500)
    w2, p2 = _ss_where({k: v for k, v in f.items() if k != "bu"})
    out["bu"] = [{"id": r["bu"], "name": r["bu"]} for r in db.records(
        f"SELECT DISTINCT bu_code AS bu FROM sub_divisions WHERE NULLIF(bu_code,'') IS NOT NULL AND id IN (SELECT ss.sub_division_id FROM sub_stations ss WHERE {w2}) ORDER BY 1", p2, limit=500)]
    w2, p2 = _ss_where({k: v for k, v in f.items() if k not in ("feeder", "substation")})
    out["substation"] = db.records(f"""SELECT ss.id, ss.name FROM sub_stations ss WHERE {w2}
        AND (EXISTS (SELECT 1 FROM feeders x WHERE x.sub_station_id = ss.id AND x.is_delete = 0)
             OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0))
        ORDER BY ss.name""", p2, limit=500)
    w2, p2 = _ss_where({k: v for k, v in f.items() if k not in ("feeder",)})
    out["feeder"] = db.records(f"""SELECT x.id, x.name FROM feeders x JOIN sub_stations ss ON ss.id = x.sub_station_id
                                   WHERE x.is_delete = 0 AND {w2} ORDER BY x.name""", p2, limit=500)
    return out


def _pole_scope(f):
    """(extra WHERE on sites alias s, params) for the filtered pole set."""
    where, p = _ss_where(f)
    w = f's."isDelete" IS NOT TRUE AND s.substation_id IN (SELECT ss.id FROM sub_stations ss WHERE {where})'
    if "feeder" in f:
        w += " AND s.feeder_id = :feeder"
    return w, p


def dashboard(f: dict | None, top: int = 12):
    f = clean(f)
    where, p = _ss_where(f)
    fcond = " AND f.id = :feeder" if "feeder" in f else ""
    tot = db.records(f"""
        SELECT (SELECT count(*) FROM sub_stations ss WHERE {where}) AS substations,
               (SELECT count(*) FROM feeders f JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.is_delete = 0 AND {where}{fcond}) AS feeders,
               (SELECT count(*) FROM distribution_transformer_master m JOIN sub_stations ss ON ss.id = m.sub_station_id
                 WHERE m.is_delete = 0 AND {where}{' AND m.feeder_id = :feeder' if 'feeder' in f else ''}) AS dtcs""", p)[0]
    pw, pp = _pole_scope(f)
    poles = net._counts(db.records(f"""SELECT {net.KIND} AS kind, count(*) AS n FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE}
                                       WHERE {pw} GROUP BY 1""", pp))
    conn = db.records(f"""
        SELECT count(*) FILTER (WHERE x.has_conn) AS connected, count(*) FILTER (WHERE NOT x.has_conn) AS disconnected FROM (
          SELECT EXISTS (SELECT 1 FROM asset_connections c WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = p.asset_id OR c.to_asset_id = p.asset_id)) AS has_conn
          FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE} WHERE {pw}) x""", pp)[0]
    by_sub = db.records(f"""
        SELECT ss.id, ss.name, ss.code,
               (SELECT count(*) FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0{fcond}) AS feeders,
               (SELECT count(*) FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0{' AND m.feeder_id = :feeder' if 'feeder' in f else ''}) AS dtcs,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE}
                 WHERE s.substation_id = ss.id AND s."isDelete" IS NOT TRUE{' AND s.feeder_id = :feeder' if 'feeder' in f else ''}) AS poles
        FROM sub_stations ss WHERE {where} AND (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id)
              OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id))
        ORDER BY poles DESC, dtcs DESC LIMIT {int(top)}""", p, limit=top)
    by_feeder = db.records(f"""
        SELECT f.id, f.name, f.code, ss.name AS substation,
               (SELECT count(*) FROM distribution_transformer_master m WHERE m.feeder_id = f.id AND m.is_delete = 0) AS dtcs,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE} WHERE s.feeder_id = f.id AND s."isDelete" IS NOT TRUE) AS poles
        FROM feeders f JOIN sub_stations ss ON ss.id = f.sub_station_id WHERE f.is_delete = 0 AND {where}{fcond}
        ORDER BY poles DESC, dtcs DESC LIMIT {int(top)}""", p, limit=top)
    by_dtc = db.records(f"""
        SELECT m.id, COALESCE(m.dtc_name, m.display_name) AS name, m.dtc_code AS code, fd.name AS feeder, ss.name AS substation,
               (SELECT count(*) FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE} WHERE s.dtc_id = m.id AND s."isDelete" IS NOT TRUE) AS poles
        FROM distribution_transformer_master m JOIN sub_stations ss ON ss.id = m.sub_station_id LEFT JOIN feeders fd ON fd.id = m.feeder_id
        WHERE m.is_delete = 0 AND {where}{' AND m.feeder_id = :feeder' if 'feeder' in f else ''} ORDER BY poles DESC LIMIT {int(top)}""", p, limit=top)
    return {"filters": f,
            "totals": {**tot, "poles": poles["total"], "ht_poles": poles["HT"], "lt_poles": poles["LT"],
                       "ht_lt_poles": poles["HT+LT"], "unspecified_poles": poles["UNSPECIFIED"]},
            "poles_connected": conn["connected"], "poles_disconnected": conn["disconnected"],
            "by_substation": by_sub, "by_feeder": by_feeder, "by_dtc": by_dtc}


def pole_rows(f: dict | None, limit: int = 20000):
    f = clean(f)
    pw, pp = _pole_scope(f)
    return db.records(f"""
        SELECT ss.name AS substation, fd.name AS feeder, m.dtc_name AS dtc, a.nin, p.painted_pole_number AS pole_number, {net.KIND} AS type,
               p.pole_type AS structure, p.pole_condition AS condition, a.latitude, a.longitude,
               CASE WHEN EXISTS (SELECT 1 FROM asset_connections c WHERE {net.ACTIVE_CONN} AND (c.from_asset_id = a.id OR c.to_asset_id = a.id))
                    THEN 'Connected' ELSE 'No connection record' END AS connection
        FROM sites s JOIN pole_asset p ON p.site_id = s.id AND {_LIVE_POLE} JOIN assets a ON a.id = p.asset_id
        LEFT JOIN sub_stations ss ON ss.id = s.substation_id LEFT JOIN feeders fd ON fd.id = s.feeder_id
        LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
        WHERE {pw} ORDER BY ss.name, fd.name, m.dtc_name, a.nin LIMIT {int(limit)}""", pp, limit=limit)


def _datasets(f, include_poles):
    d = dashboard(f, top=5000)
    t = d["totals"]
    summary = [("Substations", t["substations"]), ("Feeders", t["feeders"]), ("DTCs", t["dtcs"]), ("Poles (total)", t["poles"]),
               ("HT poles", t["ht_poles"]), ("LT poles", t["lt_poles"]), ("HT and LT poles", t["ht_lt_poles"]),
               ("Poles with a live connection record", d["poles_connected"]), ("Poles without a connection record", d["poles_disconnected"])]
    sets = [("Summary", ["Metric", "Value"], summary),
            ("Substations", ["Substation", "Code", "Feeders", "DTCs", "Poles"], [(r["name"], r["code"], r["feeders"], r["dtcs"], r["poles"]) for r in d["by_substation"]]),
            ("Feeders", ["Feeder", "Code", "Substation", "DTCs", "Poles"], [(r["name"], r["code"], r["substation"], r["dtcs"], r["poles"]) for r in d["by_feeder"]]),
            ("DTCs", ["DTC", "Code", "Feeder", "Substation", "Poles"], [(r["name"], r["code"], r["feeder"], r["substation"], r["poles"]) for r in d["by_dtc"]])]
    if "substation" in d["filters"] and include_poles:     # full Substation -> Feeder -> HT pole -> DTC -> LT pole breakdown
        from . import hierarchy
        sets += hierarchy.export_rows(d["filters"]["substation"])
    if include_poles:
        pr = pole_rows(f)
        cols = ["Substation", "Feeder", "DTC", "NIN", "Pole number", "Type", "Structure", "Condition", "Latitude", "Longitude", "Connection"]
        sets.append(("Poles", cols, [tuple(str(r[k.lower().replace(" ", "_")]) if r[k.lower().replace(" ", "_")] is not None else "" for k in cols) for r in pr]))
    return d["filters"], sets


def _filter_text(f):
    if not f:
        return "None (whole network)"
    names = {}
    for k, tbl in (("region", "regions"), ("zone", "zones"), ("circle", "circles"), ("division", "divisions"),
                   ("sub_division", "sub_divisions"), ("substation", "sub_stations"), ("feeder", "feeders")):
        if k in f:
            names[k] = db.scalar(f"SELECT name FROM {tbl} WHERE id = :i", {"i": f[k]})
    if "bu" in f:
        names["bu"] = f["bu"]
    return ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in names.items())


def to_xlsx(f, include_poles=False) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    flt, sets = _datasets(f, include_poles)
    wb = Workbook()
    wb.remove(wb.active)
    for title, cols, rows in sets:
        ws = wb.create_sheet(title)
        if title == "Summary":
            ws.append(["MSEDCL network report"]); ws.append(["Generated", dt.datetime.now().strftime("%Y-%m-%d %H:%M")])
            ws.append(["Filters", _filter_text(flt)]); ws.append([])
        ws.append(cols)
        for c in ws[ws.max_row]:
            c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A5F")
        for r in rows:
            ws.append(list(r))
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(max((len(str(c.value)) for c in col if c.value is not None), default=8) + 2, 50)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def to_pdf(f, include_poles=False) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    flt, sets = _datasets(f, include_poles)
    st = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    els = [Paragraph("MSEDCL Electrical Network Report", st["Title"]),
           Paragraph(f"Generated {dt.datetime.now():%Y-%m-%d %H:%M} &nbsp;|&nbsp; Filters: {_filter_text(flt)}", st["Normal"]), Spacer(1, 10)]
    cap = 300
    for title, cols, rows in sets:
        els.append(Paragraph(title, st["Heading2"]))
        data = [cols] + [[Paragraph(str(c if c is not None else ""), st["BodyText"]) if i < 3 and len(str(c)) > 24 else ("" if c is None else str(c)) for i, c in enumerate(r)] for r in rows[:cap]]
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F5F9")])]))
        els += [t]
        if len(rows) > cap:
            els.append(Paragraph(f"Showing first {cap} of {len(rows)} rows — the Excel export contains all rows.", st["Italic"]))
        els.append(Spacer(1, 10))
    doc.build(els)
    return buf.getvalue()
