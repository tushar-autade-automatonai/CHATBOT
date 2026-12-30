"""Reads the Excel data model, discovers the live schema and maps one to the other. Nothing here reads table rows."""
import difflib
import json
import re
from functools import lru_cache
from pathlib import Path

import openpyxl

from .. import config, db

MAPPING_FILE = Path(__file__).with_name("mapping.json")
UPLOADED = config.ROOT / "data" / "data_model.xlsx"
# never shown or validated: credentials, tokens and personal contact details
SECRET_COLUMN = re.compile(r"password|passwd|secret|token|otp|phone|mobile|e_?mail|aadhaar|pan_no", re.I)


def norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def model_path() -> Path | None:
    if config.DATA_MODEL_XLSX:
        return Path(config.DATA_MODEL_XLSX)
    if UPLOADED.is_file():
        return UPLOADED
    found = sorted((p for p in config.ROOT.glob("*.xlsx") if "datamodel" in norm(p.stem)), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def mapping() -> dict:
    return json.loads(MAPPING_FILE.read_text())


def parse_workbook(path) -> list[dict]:
    """One entry per attribute row of every sheet that has an 'Attribute/Field Name' header."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = ws.iter_rows(values_only=True)
        head = [norm(h) for h in next(rows, [])]
        if "attributefieldname" not in head:
            continue
        col = {h: i for i, h in reversed(list(enumerate(head))) if h}

        def get(row, key):
            i = col.get(key)
            v = row[i] if i is not None and i < len(row) else None
            return re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else ""

        for n, row in enumerate(rows, start=2):
            name = get(row, "attributefieldname")
            if name:
                out.append(dict(sheet=ws.title.strip(), row=n, attribute=name, mandatory=get(row, "mandatory").startswith("*"),
                                domain=get(row, "enumeratordomainlist"), description=get(row, "understandings"),
                                required_by=get(row, "requiredby")))
    wb.close()
    if not out:
        raise ValueError("No sheet with an 'Attribute/Field Name' column was found in this workbook.")
    return out


def schema() -> dict:
    """{table: {"columns": {name: {type, nullable}}, "fks": [(column, parent table, parent column)]}} for the public schema."""
    tables = {}
    for r in db.records("""SELECT c.table_name AS t, c.column_name AS c, c.data_type AS type, c.is_nullable AS nullable
                           FROM information_schema.columns c JOIN information_schema.tables i USING (table_schema, table_name)
                           WHERE c.table_schema = 'public' AND i.table_type = 'BASE TABLE' ORDER BY c.table_name, c.ordinal_position""",
                        limit=100000):
        if r["t"] in config.BLOCKED_TABLES or SECRET_COLUMN.search(r["c"]):
            continue
        tables.setdefault(r["t"], {"columns": {}, "fks": []})["columns"][r["c"]] = {"type": r["type"], "nullable": r["nullable"] == "YES"}
    for r in db.records("""SELECT cl.relname AS t, a.attname AS c, pl.relname AS pt, pa.attname AS pc
                           FROM pg_constraint k JOIN pg_class cl ON cl.oid = k.conrelid JOIN pg_class pl ON pl.oid = k.confrelid
                           JOIN pg_namespace n ON n.oid = cl.relnamespace AND n.nspname = 'public'
                           JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
                           JOIN pg_attribute pa ON pa.attrelid = k.confrelid AND pa.attnum = k.confkey[1]
                           WHERE k.contype = 'f' AND array_length(k.conkey, 1) = 1""", limit=100000):
        if r["t"] in tables and r["pt"] in tables:
            tables[r["t"]]["fks"].append((r["c"], r["pt"], r["pc"]))
    return tables


def _table_for(sheet: str, tables, overrides) -> str | None:
    hit = next((t for s, t in overrides.items() if norm(s) == norm(sheet)), None)
    if hit:
        return hit if hit in tables else None
    wanted = norm(re.sub(r"\(.*?\)", "", sheet))
    return next((t for t in tables if norm(t) in (wanted, wanted + "s", wanted + "es")), None)


def _match_columns(attrs, table, columns, aliases) -> dict:
    """{column: attribute row}. Explicit aliases first, then identical normalised names, then close spellings."""
    by_norm = {norm(c): c for c in columns}
    alias = {**aliases.get("*", {}), **aliases.get(table, {})}
    used, left = {}, []
    for a in attrs:
        key = norm(a["attribute"])
        if key in alias:
            target = alias[key]
            if target in columns:
                used.setdefault(target, a)
        elif key in by_norm:
            used.setdefault(by_norm[key], a)
        else:
            left.append(a)
    pairs = sorted(((difflib.SequenceMatcher(None, norm(a["attribute"]), norm(c)).ratio(), i, c)
                    for i, a in enumerate(left) for c in columns if c not in used), reverse=True)
    taken = set()
    for score, i, c in pairs:
        if score < 0.88:
            break
        if i not in taken and c not in used:
            used[c] = left[i]
            taken.add(i)
    return used


@lru_cache(maxsize=4)
def _load(path: str, mtime: float, map_mtime: float):
    attrs = parse_workbook(path) if path else []
    tables, cfg = schema(), mapping()
    sheets = {}
    for a in attrs:
        sheets.setdefault(a["sheet"], []).append(a)
    mapped, unmapped_sheets, missing_in_db = {}, [], []
    for sheet, rows in sheets.items():
        table = _table_for(sheet, tables, cfg.get("sheets", {}))
        if not table:
            unmapped_sheets.append({"sheet": sheet, "attributes": len(rows)})
            continue
        found = _match_columns(rows, table, tables[table]["columns"], cfg.get("attributes", {}))
        mapped.setdefault(table, {}).update(found)
        used = {id(a) for a in found.values()}
        missing_in_db += [{"sheet": sheet, "table": table, "attribute": a["attribute"], "mandatory": a["mandatory"]}
                          for a in rows if id(a) not in used]
    return dict(path=path, attributes=len(attrs), sheets=list(sheets), tables=tables, mapped=mapped,
                unmapped_sheets=unmapped_sheets, missing_in_db=missing_in_db, config=cfg)


def load() -> dict:
    p = model_path()
    if p and not p.is_file():
        raise FileNotFoundError(f"Data model workbook not found: {p}")
    return _load(str(p) if p else "", p.stat().st_mtime if p else 0, MAPPING_FILE.stat().st_mtime)


def reload():
    _load.cache_clear()
