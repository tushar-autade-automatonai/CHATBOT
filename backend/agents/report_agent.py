"""Builds downloadable Excel, CSV and PDF files from database records and earlier agents' results."""
import csv
import io
import re
import uuid

from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .. import config, reports
from . import queries
from .base import Agent

FOLDER = config.ROOT / "data" / "reports"
NAME = re.compile(r"[a-z_]+_[0-9a-f]{12}\.(xlsx|csv|pdf)")
PDF_ROWS = 300


def _safe(v):
    """No spreadsheet formulas from stored text."""
    if isinstance(v, str) and v[:1] in "=+-@\t\r" and not v.lstrip("+-").replace(".", "", 1).isdigit():
        return "'" + v
    return v


def write(kind: str, title: str, sheets: list[dict], fmt: str) -> dict:
    FOLDER.mkdir(parents=True, exist_ok=True)
    name = f"{kind}_{uuid.uuid4().hex[:12]}.{fmt}"
    path = FOLDER / name
    if fmt == "xlsx":
        wb = Workbook()
        wb.remove(wb.active)
        used = set()
        for s in sheets:
            base = re.sub(r"[\[\]:*?/\\]", " ", s["title"])[:28] or "Sheet"
            sheet_name, n = base, 2
            while sheet_name.lower() in used:
                sheet_name, n = f"{base[:25]} {n}", n + 1
            used.add(sheet_name.lower())
            ws = wb.create_sheet(sheet_name)
            ws.append(s["columns"])
            for c in ws[1]:
                c.font = Font(bold=True)
            for row in s["rows"]:
                ws.append([_safe(v) for v in row])
            ws.freeze_panes = "A2"
        wb.save(path)
    elif fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        for s in sheets:
            w.writerow([s["title"]])
            w.writerow(s["columns"])
            w.writerows([[_safe(v) for v in r] for r in s["rows"]])
            w.writerow([])
        path.write_text("\ufeff" + buf.getvalue(), encoding="utf-8")
    else:
        styles = getSampleStyleSheet()
        cell = styles["BodyText"].clone("cell", fontSize=6.5, leading=8)
        esc = lambda v: str("" if v is None else v).replace("&", "&amp;").replace("<", "&lt;")
        flow = [Paragraph(esc(title), styles["Title"])]
        for s in sheets:
            flow += [Paragraph(esc(s["title"]), styles["Heading2"])]
            data = [[Paragraph(esc(v), cell) for v in r] for r in [s["columns"]] + s["rows"][:PDF_ROWS]]
            t = Table(data, repeatRows=1, colWidths=[770 / len(s["columns"])] * len(s["columns"]))
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow.append(t)
            if len(s["rows"]) > PDF_ROWS:
                flow.append(Paragraph(f"First {PDF_ROWS} of {len(s['rows']):,} rows. The Excel file holds all of them.", styles["Italic"]))
            flow.append(Spacer(1, 10))
        SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=30, rightMargin=30).build(flow)
    return {"name": name, "url": f"/api/agents/report/{name}", "title": title, "rows": sum(len(s["rows"]) for s in sheets)}


class ReportAgent(Agent):
    key, name = "report", "Report Generation Agent"
    role = "Excel, CSV and PDF inventories, error lists and feeder-wise reports."

    def do_build(self, task, shared):
        what, fmt = task.params.get("report", "network"), task.params.get("format", "xlsx")
        sheets = []
        if what in ("ht_poles", "lt_poles"):
            level = what[:2].upper()
            cols, rows, _ = queries.poles(task, level)
            sheets = [{"title": f"{level} pole inventory", "columns": cols, "rows": rows}]
        elif what == "dtcs":
            cols, rows, _ = queries.dtcs(task)
            sheets = [{"title": "DTC inventory", "columns": cols, "rows": rows}]
        else:
            if what == "network":
                if task.kind in ("all", "substation", "feeder"):
                    filters = reports.clean({task.kind: task.scope_id} if task.kind != "all" else {})
                    sheets += [{"title": t, "columns": list(c), "rows": [list(r) for r in rows]} for t, c, rows in reports._datasets(filters, False)[1]]
                for title, level in (("HT poles", "HT"), ("LT poles", "LT")):
                    cols, rows, _ = queries.poles(task, level)
                    sheets.append({"title": title, "columns": cols, "rows": rows})
                cols, rows, _ = queries.dtcs(task)
                sheets.append({"title": "DTC inventory", "columns": cols, "rows": rows})
            # what the other agents found in this run
            sheets += [{"title": t["title"], "columns": t["columns"], "rows": t["rows"]} for r in shared.get("results", []) for t in r.tables]
        if not any(s["rows"] for s in sheets):
            return self.result("build", "There are no records to report for this request.", status="skipped")
        meta = write(what, f"{what.replace('_', ' ').title()} report - {task.scope_name}", sheets, fmt)
        shared.setdefault("files", []).append(meta)
        return self.result("build", f"{fmt.upper()} report ready: {len(sheets)} section(s), {meta['rows']:,} rows.",
                           facts={"rows": meta["rows"]}, evidence=["the same queries as the answer above"])
