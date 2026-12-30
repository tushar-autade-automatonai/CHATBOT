"""Runs the rules as SQL. Counts use one aggregate query per table; records are fetched a page at a time."""
from cachetools import TTLCache

from .. import db
from . import model, rules as R

CORE_TABLES = ("sub_stations", "feeders", "distribution_transformer_master", "sites", "assets", "pole_asset", "asset_connections",
               "zones", "circles", "divisions", "sub_divisions")
LEVELS = ("region", "zone", "circle", "division", "sub_division")
FILTER_KEYS = LEVELS + ("bu", "substation", "feeder")
_rules = TTLCache(maxsize=256, ttl=600)
_counts = TTLCache(maxsize=512, ttl=300)


def clear():
    _rules.clear()
    _counts.clear()
    model.reload()


def tables(m=None) -> list[str]:
    """Every table the Excel documents, plus the core network tables."""
    m = m or model.load()
    names = list(CORE_TABLES) + sorted(m["mapped"])
    return [t for t in dict.fromkeys(names) if t in m["tables"] and "id" in m["tables"][t]["columns"]]


def rules_for(table: str) -> list[dict]:
    m = model.load()
    key = (m["path"], table)
    if key not in _rules:
        _rules[key] = R.build(m, table)
    return _rules[key]


def links(table: str):
    """SQL expressions (over alias t) for the substation and feeder a row belongs to; None when there is no link."""
    cols = model.load()["tables"][table]["columns"]
    by_site = "(SELECT x.{f} FROM sites x WHERE x.id = t.site_id)"
    by_asset = "(SELECT x.{f} FROM assets a JOIN sites x ON x.id = a.site_id WHERE a.id = t.{key})"
    key = "asset_id" if "asset_id" in cols else "from_asset_id" if "from_asset_id" in cols else None

    def link(site_field):
        if "site_id" in cols:
            return by_site.format(f=site_field)
        return by_asset.format(f=site_field, key=key) if key else None

    if table == "sub_stations":
        station, feeder = "t.id", None
    elif table == "feeders":
        station, feeder = "t.sub_station_id", "t.id"
    else:
        station = next((f"t.{c}" for c in ("sub_station_id", "substation_id") if c in cols), None) or link("substation_id")
        feeder = "t.feeder_id" if "feeder_id" in cols else link("feeder_id")
    return station, feeder


def scope(table: str, filters: dict):
    """SQL condition for the hierarchy filters, or None when this table cannot be linked to that level."""
    cols = model.load()["tables"][table]["columns"]
    station, feeder = links(table)
    where, params = [], {}
    for name, value in filters.items():
        if value in (None, "") or name not in FILTER_KEYS:
            continue
        params["f_" + name] = value
        if name == "substation":
            cond = station and f"{station} = :f_{name}"
        elif name == "feeder":
            cond = feeder and f"{feeder} = :f_{name}"
        elif name == "bu":
            cond = station and f"{station} IN (SELECT s.id FROM sub_stations s JOIN sub_divisions d ON d.id = s.sub_division_id WHERE d.bu_code = :f_bu)"
        elif f"{name}_id" in cols:
            cond = f"t.{name}_id = :f_{name}"
        elif table == name + "s" or (name == "sub_division" and table == "sub_divisions"):
            cond = f"t.id = :f_{name}"
        else:
            cond = station and f"{station} IN (SELECT id FROM sub_stations WHERE {name}_id = :f_{name})"
        if not cond:
            return None
        where.append(cond)
    return " AND ".join(where) or "TRUE", params


def _base(table, filters):
    found = scope(table, filters)
    if found is None:
        return None
    cols = model.load()["tables"][table]["columns"]
    return f"{R.live(table, cols)} AND {found[0]}", found[1]


def table_counts(table: str, filters: dict) -> dict | None:
    """{total, clean, hits: {rule id: rows}} from a single pass over the table."""
    base = _base(table, filters)
    if base is None:
        return None
    key = (model.load()["path"], table, tuple(sorted((k, v) for k, v in filters.items() if v not in (None, ""))))
    if key in _counts:
        return _counts[key]
    rules = rules_for(table)
    where, params = base
    for r in rules:
        params = {**params, **r["params"]}
    selects = ["count(*)"] + [f"count(*) FILTER (WHERE {r['where']})" for r in rules]
    bad = [r["where"] for r in rules if r["confirmed"]]
    selects.append(f"count(*) FILTER (WHERE NOT ({' OR '.join(bad)}))" if bad else "count(*)")
    row = db.query(f"SELECT {', '.join(selects)} FROM {R.q(table)} t WHERE {where}", params, 1, timeout_ms=120000)[1][0]
    _counts[key] = dict(total=row[0], clean=row[-1], hits={r["id"]: n for r, n in zip(rules, row[1:-1])})
    return _counts[key]


def _matches(r, table=None, column=None, category=None, severity=None):
    wanted = lambda v: None if v in (None, "", []) else (v if isinstance(v, (list, tuple, set)) else [v])
    return all(not w or r[f] in w for f, w in (("table", wanted(table)), ("column", wanted(column)),
                                                ("category", wanted(category)), ("severity", wanted(severity))))


def summary(filters: dict | None = None, table=None, column=None, category=None, severity=None) -> dict:
    """Totals and one line per rule that found something."""
    filters = filters or {}
    m = model.load()
    names = [t for t in tables(m) if not table or t in ([table] if isinstance(table, str) else table)]
    findings, per_table, skipped = [], [], []
    records = clean = checks = failed = 0
    for t in names:
        c = table_counts(t, filters)
        if c is None:
            skipped.append(t)
            continue
        chosen = [r for r in rules_for(t) if _matches(r, column=column, category=category, severity=severity)]
        records += c["total"]
        clean += c["clean"]
        checks += c["total"] * sum(1 for r in chosen if r["confirmed"])
        failed += sum(c["hits"][r["id"]] for r in chosen if r["confirmed"])
        per_table.append(dict(table=t, records=c["total"], clean=c["clean"], rules=len(rules_for(t)),
                              findings=sum(c["hits"][r["id"]] for r in chosen), in_excel=t in m["mapped"]))
        findings += [{k: r[k] for k in ("id", "table", "column", "category", "severity", "expected", "reason", "source", "confirmed")}
                     | {"count": c["hits"][r["id"]], "label": R.CATEGORIES[r["category"]]} for r in chosen if c["hits"][r["id"]]]
    findings.sort(key=lambda f: (R.SEVERITIES.index(f["severity"]), -f["count"], f["id"]))
    total = lambda *cats: sum(f["count"] for f in findings if f["category"] in cats and f["confirmed"])
    totals = dict(tables=len(per_table), attributes=sum(len(m["tables"][t["table"]]["columns"]) for t in per_table),
                  records=records, validated_records=records, clean_records=clean, missing=total("missing"),
                  incorrect=total("value", "format", "range", "geo", "consistency"), duplicates=total("duplicate"),
                  reference_errors=total("reference", "hierarchy"), suspicious=sum(f["count"] for f in findings if not f["confirmed"]),
                  checks=checks, failed=failed, quality=round(100 * (1 - failed / checks), 2) if checks else None)
    return dict(totals=totals, findings=findings, tables=per_table, skipped_tables=skipped,
                by_severity={s: sum(f["count"] for f in findings if f["severity"] == s) for s in R.SEVERITIES},
                model=m["path"].rsplit("/", 1)[-1])


def find_rule(rule_id: str) -> dict | None:
    table = rule_id.split(".", 1)[0]
    if table not in tables():
        return None
    return next((r for r in rules_for(table) if r["id"] == rule_id), None)


def _label_columns(cols):
    return [c for c in ("nin", "code", "dtc_code", "name", "dtc_name") if c in cols][:2]


def records(rule_id: str, filters: dict | None = None, page: int = 1, page_size: int = 50) -> dict | None:
    """One page of the rows that break a rule, with the value that was found."""
    r = find_rule(rule_id)
    if not r:
        return None
    filters = filters or {}
    base = _base(r["table"], filters)
    if base is None:
        return dict(rows=[], total=0, page=page, page_size=page_size)
    cols = model.load()["tables"][r["table"]]["columns"]
    labels = _label_columns(cols)
    where, params = base
    params = {**params, **r["params"], "lim": page_size, "off": (page - 1) * page_size}
    station, feeder = links(r["table"])
    names = [f"(SELECT x.name FROM {tb} x WHERE x.id = {expr})" if expr else "NULL" for tb, expr in (("sub_stations", station), ("feeders", feeder))]
    select = ", ".join(["t.id", f"t.{R.q(r['column'])}::text"] + names + [f"t.{R.q(c)}::text" for c in labels])
    rows = db.query(f"SELECT {select} FROM {R.q(r['table'])} t WHERE {where} AND {r['where']} ORDER BY t.id LIMIT :lim OFFSET :off",
                    params, page_size, timeout_ms=60000)[1]
    out = []
    for row in rows:
        value = row[1]
        item = dict(table=r["table"], attribute=r["column"], record_id=row[0], value=value,
                    substation=row[2], feeder=row[3], record=" · ".join(x for x in row[4:] if x), expected=r["expected"], error_type=R.CATEGORIES[r["category"]],
                    severity=r["severity"], reason=r["reason"], source=r["source"], rule_id=r["id"], confirmed=r["confirmed"])
        if r["fix"] and value in r["fix"]:
            item["suggestion"] = r["fix"][value]
        elif r["id"].endswith(".swapped"):
            item["suggestion"] = "Swap latitude and longitude"
        out.append(item)
    total = table_counts(r["table"], filters)["hits"][rule_id]
    return dict(rows=out, total=total, page=page, page_size=page_size)


def record_detail(table: str, record_id: int) -> dict | None:
    """The full row, what it points to, and every rule it breaks."""
    if table not in tables():
        return None
    m = model.load()
    info = m["tables"][table]
    cols = [c for c, meta in info["columns"].items() if meta["type"] != "USER-DEFINED"]
    found = db.query(f"SELECT {', '.join(R.q(c) for c in cols)} FROM {R.q(table)} t WHERE t.id = :id", {"id": record_id}, 1)[1]
    if not found:
        return None
    row = dict(zip(cols, found[0]))
    rules = rules_for(table)
    params = {"id": record_id}
    for r in rules:
        params.update(r["params"])
    alive = R.live(table, info["columns"])
    hits = db.query(f"SELECT {', '.join(r['where'] for r in rules) or 'FALSE'} FROM {R.q(table)} t WHERE t.id = :id AND {alive}",
                    params, 1, timeout_ms=60000)[1]
    broken = [{k: r[k] for k in ("id", "column", "severity", "expected", "reason", "source", "confirmed")} | {"value": row.get(r["column"])}
              for r, hit in zip(rules, hits[0]) if hit] if hits and rules else []
    related = []
    for column, parent, pcol in info["fks"]:
        if row.get(column) is None:
            continue
        pcols = m["tables"][parent]["columns"]
        show = [c for c in ["id"] + _label_columns(pcols) if c in pcols]
        linked = db.records(f"SELECT {', '.join(R.q(c) for c in show)} FROM {R.q(parent)} WHERE {R.q(pcol)} = :v", {"v": row[column]}, 1)
        if linked:
            related.append(dict(column=column, table=parent, record=linked[0]))
    return dict(table=table, id=record_id, record=row, related=related, findings=broken, deleted=not hits)


def attributes(table: str, filters: dict | None = None) -> list[dict] | None:
    """Every column of one table: what the Excel says about it and what the data shows."""
    m = model.load()
    if table not in tables(m):
        return None
    info = m["tables"][table]
    mapped = m["mapped"].get(table, {})
    base = _base(table, filters or {})
    cols = list(info["columns"])
    missing = {}
    if base:
        selects = ", ".join(f"count(*) FILTER (WHERE {R.blank(c)})" for c in cols)
        row = db.query(f"SELECT {selects} FROM {R.q(table)} t WHERE {base[0]}", base[1], 1, timeout_ms=120000)[1][0]
        missing = dict(zip(cols, row))
    counts = table_counts(table, filters or {})
    fks = {c: f"{p}.{pc}" for c, p, pc in info["fks"]}
    out = []
    for c in cols:
        a = mapped.get(c)
        mine = [r for r in rules_for(table) if r["column"] == c]
        business = [r for r in mine if r["source"].startswith("Excel") or r["category"] in ("duplicate", "reference", "hierarchy", "geo", "consistency")]
        out.append(dict(table=table, column=c, type=info["columns"][c]["type"], nullable=info["columns"][c]["nullable"],
                        attribute=a["attribute"] if a else None, description=a["description"] if a else None,
                        domain=a["domain"] if a else None, mandatory=a["mandatory"] if a else None,
                        allowed=R.allowed_values(a["domain"]) if a else [], related=fks.get(c),
                        rules=[r["expected"] for r in mine], missing=missing.get(c),
                        invalid=sum(counts["hits"][r["id"]] for r in mine if r["confirmed"] and r["category"] != "missing") if counts else None,
                        status="Checked" if business else "Requires clarification"))
    return out


def conflicts(m=None) -> list[str]:
    """Places where the Excel description and the stored data disagree. These need a decision, not a correction."""
    m = m or model.load()
    out = []
    for column, word, other, box in (("location_code_x", "longitude", "latitude", (1, 3)), ("location_code_y", "latitude", "longitude", (0, 2))):
        a = m["mapped"].get("pole_asset", {}).get(column)
        if a and a["description"].lower().startswith(word):
            lo, hi = R.config.GPS_BBOX[box[0]], R.config.GPS_BBOX[box[1]]
            n, fit = db.query(f"SELECT count({column}), count(*) FILTER (WHERE {column} BETWEEN {lo} AND {hi}) FROM pole_asset",
                              None, 1)[1][0]
            if n and fit / n > 0.9:
                out.append(f"The Excel says pole '{a['attribute']}' is {word}, but {fit:,} of {n:,} stored {column} values are {other}s.")
    return out


def schema_gap() -> dict:
    m = model.load()
    documented = {t: set(v) for t, v in m["mapped"].items()}
    extra = [dict(table=t, column=c) for t in tables(m) for c in m["tables"][t]["columns"]
             if c != "id" and c not in documented.get(t, set())]
    return dict(model=m["path"].rsplit("/", 1)[-1], conflicts=conflicts(m), excel_attributes=m["attributes"], mapped=sum(len(v) for v in m["mapped"].values()),
                missing_in_database=m["missing_in_db"], unmapped_sheets=m["unmapped_sheets"], undocumented_columns=extra)


def filter_options() -> dict:
    out = {}
    for name, table in (("region", "regions"), ("zone", "zones"), ("circle", "circles"), ("division", "divisions"),
                        ("sub_division", "sub_divisions")):
        out[name] = db.records(f"SELECT id, name FROM {table} WHERE COALESCE(is_delete::text, '0') IN ('0','false') ORDER BY name", limit=5000)
    out["bu"] = [r["bu"] for r in db.records("SELECT DISTINCT bu_code AS bu FROM sub_divisions WHERE bu_code <> '' ORDER BY 1", limit=5000)]
    out["substation"] = db.records("""SELECT id, name FROM sub_stations ss WHERE is_delete = 0
                                      AND EXISTS (SELECT 1 FROM sites s WHERE s.substation_id = ss.id) ORDER BY name""", limit=5000)
    out["feeder"] = db.records("SELECT id, name FROM feeders WHERE is_delete = 0 ORDER BY name", limit=5000)
    out["table"] = {t: list(model.load()["tables"][t]["columns"]) for t in tables()}
    out["category"] = R.CATEGORIES
    out["severity"] = list(R.SEVERITIES)
    return out
