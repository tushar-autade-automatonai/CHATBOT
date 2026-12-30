"""Turns the data model and schema into SQL conditions. Each rule is true for a row that breaks it (alias `t`)."""
import re

from .. import config, db, network as net

SEVERITIES = ("critical", "high", "medium", "low", "review")
CATEGORIES = {
    "missing": "Missing mandatory value", "value": "Unsupported value", "format": "Invalid format or type", "range": "Out of range",
    "duplicate": "Duplicate record", "reference": "Invalid reference", "hierarchy": "Incorrect hierarchy mapping",
    "consistency": "Inconsistent between records", "geo": "Geographical error", "anomaly": "Suspicious value",
}
TEXT_TYPES = ("character varying", "text", "character")
NUMBER_TYPES = ("integer", "bigint", "smallint", "numeric", "double precision", "real")
_OPEN_LIST = re.compile(r"\bothers?\b", re.I)
_UNITS = {"kw", "kva", "kv", "v", "a", "mm", "m", "kg", "hz", "ohm", "vdc", "vac", "l", "w", "d"}
_IDENTIFIERS = {"nin": "high", "gis_feature_id": "medium", "serial_number": "medium", "meter_serial_number": "medium",
                "dtc_code": "medium"}


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def blank(column: str) -> str:
    return f"(t.{q(column)} IS NULL OR btrim(t.{q(column)}::text) = '')"


def live(table: str, columns, alias: str = "t") -> str:
    """Condition that keeps soft-deleted rows out of every check."""
    out = []
    if "isDelete" in columns:
        out.append(f'{alias}."isDelete" IS NOT TRUE')
    if "is_delete" in columns:
        out.append(f"COALESCE({alias}.is_delete::text, '0') IN ('0', 'false')")
    if table == "pole_asset":
        out.append(f'NOT EXISTS (SELECT 1 FROM assets x WHERE x.id = {alias}.asset_id AND x."isDelete" IS TRUE)')
        out.append(f'NOT EXISTS (SELECT 1 FROM sites x WHERE x.id = {alias}.site_id AND x."isDelete" IS TRUE)')
    return " AND ".join(out) or "TRUE"


def rule(table, column, category, severity, where, expected, reason, source, params=None, confirmed=True, fix=None, key=None):
    return dict(id=f"{table}.{column}.{key or category}", table=table, column=column, category=category, severity=severity,
                where=f"COALESCE(({where}), FALSE)", expected=expected, reason=reason, source=source, params=params or {},
                confirmed=confirmed, fix=fix)


def allowed_values(domain: str) -> list[str]:
    """Values of an Excel domain cell, only when it really is a closed list ('A / B / C' or '1,2,3').
    A single entry ('Bend', '6', '1 MVA') is an example, not a rule."""
    if not domain or _OPEN_LIST.search(domain):
        return []
    if re.fullmatch(r"\d+(?:\s*,\s*\d+)+", domain):
        return [v.strip() for v in domain.split(",")]
    parts = [p.strip() for p in domain.split("/") if p.strip()]
    if len(parts) < 2 or any(len(p) > 30 or "(" in p for p in parts) or all(p.lower().split()[-1] in _UNITS for p in parts):
        return []
    return parts


def _fit(table, column, values, live_sql):
    """(condition for a value outside the list, params, share of recorded values that fit). A value fits when it
    contains a listed entry as whole words, so 'Normal Open' fits 'open'. 'NA' / 'Not applicable' are not judged."""
    pattern = r"\m(" + "|".join(re.escape(v.lower()) for v in values) + r")\M"
    present = f"NOT {blank(column)} AND lower(btrim(t.{q(column)}::text)) NOT IN ('na', 'n/a', 'not applicable', 'nil', 'none')"
    outside = f"{present} AND lower(t.{q(column)}::text) !~ :{column}_v"
    total, bad = db.query(f"SELECT count(*) FILTER (WHERE {present}), count(*) FILTER (WHERE {outside}) FROM {q(table)} t WHERE {live_sql}",
                          {f"{column}_v": pattern}, 1, timeout_ms=60000)[1][0]
    return outside, {f"{column}_v": pattern}, (total - bad) / total if total else 1.0


def _excel_rules(table, columns, mapped, live_sql):
    out = []
    for column, a in mapped.items():
        if column == "id":
            continue
        kind = columns[column]["type"]
        src = f"Excel sheet '{a['sheet']}' row {a['row']} ({a['attribute']})"
        if a["mandatory"]:
            out.append(rule(table, column, "missing", "high", blank(column), "A value is mandatory (*)",
                            f"'{a['attribute']}' is mandatory and is empty.", src))
        values = allowed_values(a["domain"])
        present = f"NOT {blank(column)}"
        if values and kind in TEXT_TYPES:
            outside, params, share = _fit(table, column, values, live_sql)
            # Many domain cells describe the content ("Image file ID / name") and are not lists of allowed values.
            # When most recorded values do not fit, the cell cannot be used as a rule.
            if share >= 0.5:
                sure = share >= 0.9
                out.append(rule(table, column, "value", "medium" if sure else "low", outside, "One of: " + " / ".join(values),
                                "The value is not in the Excel domain list.", src, params, confirmed=sure))
        elif values and kind in NUMBER_TYPES and all(v.isdigit() for v in values):
            out.append(rule(table, column, "value", "medium", f"t.{q(column)} IS NOT NULL AND t.{q(column)}::numeric <> ALL(:{column}_v)",
                            "One of: " + ", ".join(values), "The value is not in the Excel domain list.", src,
                            {f"{column}_v": [int(v) for v in values]}))
        if kind in TEXT_TYPES:
            patterns = {"date": (r"^\s*(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})", "A date"),
                        "yyyy": (r"^\s*(19|20)\d{2}\s*$", "A four-digit year"),
                        "count": (r"^\s*\d+\s*$", "A whole number")}
            hit = patterns.get(a["domain"].strip().lower())
            if hit:
                out.append(rule(table, column, "format", "medium", f"{present} AND t.{q(column)} !~ :{column}_re", hit[1],
                                f"The Excel expects {hit[1].lower()}.", src, {f"{column}_re": hit[0]}))
        if "0–100" in a["description"] + a["domain"] or "0-100" in a["description"] + a["domain"]:
            number = f"t.{q(column)}::numeric" if kind in NUMBER_TYPES else None
            if number:
                out.append(rule(table, column, "range", "medium", f"{number} < 0 OR {number} > 100", "0 to 100",
                                "The value is outside the range given in the Excel.", src))
    return out


def _anomaly_rules(table, columns, live_sql):
    """Statistical checks. These point at unusual values; they are never counted as confirmed errors."""
    out = []
    numeric = [c for c, m in columns.items() if m["type"] in NUMBER_TYPES
               and not re.search(r"(^id$|_id$|_by$|latitude|longitude|location_code|sequence|year|code)", c)]
    if numeric:
        stats = ", ".join(f"percentile_cont(ARRAY[0.25, 0.75]) WITHIN GROUP (ORDER BY t.{q(c)}::float8), count(t.{q(c)})" for c in numeric)
        row = db.query(f"SELECT {stats} FROM {q(table)} t WHERE {live_sql}", None, 1, timeout_ms=60000)[1][0]
        for i, c in enumerate(numeric):
            quartiles, n = row[2 * i], row[2 * i + 1]
            out.append(rule(table, c, "range", "medium", f"t.{q(c)} < 0", "Zero or more", "A physical quantity cannot be negative.",
                            "Physical sanity check", key="negative"))
            if quartiles and n >= 30 and quartiles[1] > quartiles[0]:
                spread = quartiles[1] - quartiles[0]
                lo, hi = quartiles[0] - 3 * spread, quartiles[1] + 3 * spread
                out.append(rule(table, c, "anomaly", "review", f"t.{q(c)}::float8 < :{c}_lo OR t.{q(c)}::float8 > :{c}_hi",
                                f"Typically {max(lo, 0):g} to {hi:g}", "Far from the values in the other records.",
                                "Statistical outlier (3 x interquartile range)", {f"{c}_lo": lo, f"{c}_hi": hi}, confirmed=False, key="outlier"))
    for c, m in columns.items():
        if m["type"] not in TEXT_TYPES or re.search(r"name|remark|description|address|nin|code|number|_by$", c):
            continue
        rows = db.query(f"""SELECT t.{q(c)}, count(*) FROM {q(table)} t WHERE {live_sql} AND NOT {blank(c)}
                            GROUP BY 1 ORDER BY 2 DESC, 1""", None, 61, timeout_ms=60000)[1]
        if len(rows) > 60:
            continue
        common, variants = {}, {}
        for value, _ in rows:
            key = re.sub(r"[^a-z0-9]", "", value.lower())
            if common.setdefault(key, value) != value:
                variants[value] = common[key]
        if variants:
            out.append(rule(table, c, "anomaly", "low", f"t.{q(c)} = ANY(:{c}_alt)",
                            "Usual spelling: " + ", ".join(sorted(set(variants.values()))),
                            "Same meaning as a more common value but spelled differently.", "Spelling comparison within the column",
                            {f"{c}_alt": list(variants)}, confirmed=False, fix=variants, key="spelling"))
    return out


def _geo_rules(table, columns):
    pairs = [("latitude", "longitude"), ("location_code_x", "location_code_y")]
    out = []
    min_lon, min_lat, max_lon, max_lat = config.GPS_BBOX
    for lat, lon in pairs:
        if lat not in columns or lon not in columns or columns[lat]["type"] not in NUMBER_TYPES:
            continue
        a, b = f"t.{q(lat)}", f"t.{q(lon)}"
        both = f"{a} IS NOT NULL AND {b} IS NOT NULL"
        swapped = f"{both} AND {a} BETWEEN {min_lon} AND {max_lon} AND {b} BETWEEN {min_lat} AND {max_lat}"
        src = "Service area box (GPS_BBOX setting)"
        out.append(rule(table, lat, "geo", "high", f"{a} = 0 OR {b} = 0", "Real coordinates", "Coordinate is zero.", src, key="zero"))
        out.append(rule(table, lat, "geo", "high", swapped, f"Latitude {min_lat}-{max_lat}, longitude {min_lon}-{max_lon}",
                        "Latitude and longitude appear to be swapped.", src, key="swapped"))
        out.append(rule(table, lat, "geo", "high",
                        f"{both} AND {a} <> 0 AND {b} <> 0 AND NOT ({swapped}) AND ({a} NOT BETWEEN {min_lat} AND {max_lat} "
                        f"OR {b} NOT BETWEEN {min_lon} AND {max_lon})",
                        f"Latitude {min_lat}-{max_lat}, longitude {min_lon}-{max_lon}", "Point is outside the service area.", src, key="outside"))
    return out


def _structure_rules(table, info, tables):
    """Referential, duplicate and hierarchy checks, built from whichever columns the table really has."""
    cols = info["columns"]
    out = []
    for column, parent, pcol in info["fks"]:
        pcols = tables[parent]["columns"]
        dead = []
        if "isDelete" in pcols:
            dead.append('p."isDelete" IS TRUE')
        if "is_delete" in pcols:
            dead.append("COALESCE(p.is_delete::text, '0') NOT IN ('0', 'false')")
        if dead:
            out.append(rule(table, column, "reference", "critical",
                            f"EXISTS (SELECT 1 FROM {q(parent)} p WHERE p.{q(pcol)} = t.{q(column)} AND ({' OR '.join(dead)}))",
                            f"An active {parent} record", f"Points to a deleted {parent} record.", "Database foreign key", key="deleted_parent"))
    for column, severity in _IDENTIFIERS.items():
        # sites and connections only copy the identifiers of other records, so repeats there are expected
        if column in cols and table not in ("sites", "asset_connections"):
            key = ["asset_type_code", column] if "asset_type_code" in cols else [column]
            mine, theirs = ", ".join(f"t.{q(c)}" for c in key), ", ".join(f"d.{q(c)}" for c in key)
            out.append(rule(table, column, "duplicate", severity,
                            f"NOT {blank(column)} AND t.{q(column)} !~* '/null$' AND ({mine}) IN (SELECT {theirs} FROM {q(table)} d "
                            f"WHERE {live(table, cols, 'd')} GROUP BY {theirs} HAVING count(*) > 1)",
                            "Unique", "The same identifier is on more than one active record.", "Identifier uniqueness",
                            confirmed=column != "dtc_code"))
    chain = [("zone_id", "zones", "region_id"), ("circle_id", "circles", "zone_id"), ("division_id", "divisions", "circle_id"),
             ("sub_division_id", "sub_divisions", "division_id")]
    for child, parent, above in chain:
        if child in cols and above in cols and above in tables.get(parent, {}).get("columns", {}):
            out.append(rule(table, child, "hierarchy", "critical",
                            f"EXISTS (SELECT 1 FROM {parent} p WHERE p.id = t.{child} AND p.{above} <> t.{above})",
                            f"Its {parent} record belongs to the same {above[:-3]}",
                            f"The {child[:-3]} does not belong to the {above[:-3]} on this record.", "MSEDCL hierarchy", key="chain"))
    return out


def _special_rules(table, cols):
    h = "MSEDCL hierarchy"
    R = []
    add = lambda *a, **k: R.append(rule(table, *a, **k))
    if table in ("feeders", "distribution_transformer_master") and "sub_station_id" in cols:
        for level in ("circle_id", "division_id", "sub_division_id"):
            if level in cols:
                add("sub_station_id", "hierarchy", "high",
                    f"EXISTS (SELECT 1 FROM sub_stations p WHERE p.id = t.sub_station_id AND p.{level} <> t.{level})",
                    f"Same {level[:-3]} as the substation", f"The {level[:-3]} differs from the substation's {level[:-3]}.", h, key=level)
    if table == "distribution_transformer_master":
        add("feeder_id", "hierarchy", "critical",
            "EXISTS (SELECT 1 FROM feeders f WHERE f.id = t.feeder_id AND f.sub_station_id <> t.sub_station_id)",
            "A feeder of the DTC's own substation", "The DTC's feeder belongs to another substation.", h)
    if table == "pole_asset":
        site = "EXISTS (SELECT 1 FROM sites s {join} WHERE s.id = t.site_id AND {cond})"
        kind = net.KIND.replace("p.", "t.")
        add("site_id", "reference", "critical", "t.site_id IS NULL", "Every pole has a site", "The pole has no site.", h, key="no_site")
        add("site_id", "hierarchy", "critical", site.format(join="JOIN feeders f ON f.id = s.feeder_id", cond="f.sub_station_id <> s.substation_id"),
            "Feeder and site in the same substation", "The pole's feeder belongs to another substation.", h, key="feeder_substation")
        add("site_id", "hierarchy", "high", site.format(join="JOIN distribution_transformer_master m ON m.id = s.dtc_id",
                                                        cond="m.feeder_id <> s.feeder_id"),
            "Site feeder equals its DTC's feeder", "The pole is on a different feeder from its DTC.", h, key="dtc_feeder")
        add("site_id", "hierarchy", "high", f"{kind} = 'LT' AND " + site.format(join="", cond="s.dtc_id IS NULL"),
            "An LT pole is assigned to a DTC", "LT pole without a DTC.", h, key="lt_without_dtc")
        add("asset_id", "hierarchy", "high", f"NOT {net.POLE_CONNECTED.replace('p.', 't.')}",
            "At least one incoming or outgoing connection", "Orphan pole: no incoming and no outgoing connection.",
            "Orphan pole definition", key="orphan")
        add("voltage_level", "consistency", "medium",
            "(t.pole_category ILIKE 'LT%' AND t.voltage_level ~* '^(11|22|33)') OR (t.pole_category = 'HT Pole' AND t.voltage_level ILIKE 'LT%')",
            "Voltage agrees with the HT/LT category", "Voltage level contradicts the pole category.", h)
        add("nin", "format", "medium", "t.nin ~* '/null$'", "NIN ends in a pole number", "NIN ends in 'null' instead of a pole number.",
            "Placeholder check", key="placeholder")
        add("nin", "format", "review",
            "t.nin IS NOT NULL AND " + site.format(join="JOIN sub_stations ss ON ss.id = s.substation_id",
                                                   cond="split_part(t.nin, '/', 2) <> ss.code"),
            "Second NIN part is the substation code (seen in the data; the Excel defines no NIN format)",
            "NIN does not carry this substation's code.", "Observed NIN pattern", confirmed=False, key="pattern")
        add("location_code_x", "consistency", "medium",
            "EXISTS (SELECT 1 FROM assets a WHERE a.id = t.asset_id AND (abs(a.latitude - t.location_code_x) > 0.000001 "
            "OR abs(a.longitude - t.location_code_y) > 0.000001))",
            "Same position as the asset record", "The pole record and asset record give different positions.", "Cross-table check")
    if table == "sites":
        for column, parent, pcol, ref in (("feeder_code", "feeders", "code", "feeder_id"), ("dtc_code", "distribution_transformer_master", "dtc_code", "dtc_id")):
            if column in cols and ref in cols:
                add(column, "consistency", "medium",
                    f"NOT {blank(column)} AND EXISTS (SELECT 1 FROM {parent} p WHERE p.id = t.{ref} AND p.{pcol} <> t.{column})",
                    f"Same {pcol} as the linked {parent} record", "The copied code differs from the linked record.", "Cross-table check")
        add("feeder_id", "hierarchy", "critical",
            "EXISTS (SELECT 1 FROM feeders f WHERE f.id = t.feeder_id AND f.sub_station_id <> t.substation_id)",
            "A feeder of the site's substation", "The site's feeder belongs to another substation.", h)
    if table == "assets":
        add("parent_asset_id", "hierarchy", "critical",
            "t.parent_asset_id = t.id OR (t.asset_type_code = 'DISTRIBUTION_TRANSFORMER' AND t.parent_asset_id IS NOT NULL) OR "
            "(t.asset_type_code = 'POLE' AND EXISTS (SELECT 1 FROM assets p WHERE p.id = t.parent_asset_id AND p.asset_type_code = 'DISTRIBUTION_TRANSFORMER'))",
            "A valid parent asset", "Invalid parent-child relationship.", h, key="nesting")
    if table == "asset_connections":
        kind = lambda side: (f"(SELECT {net.KIND} FROM pole_asset p WHERE p.asset_id = t.{side}_asset_id LIMIT 1)")
        add("from_asset_id", "hierarchy", "critical", "t.from_asset_id = t.to_asset_id", "Two different assets",
            "An asset is connected to itself.", h, key="self")
        add("from_asset_id", "hierarchy", "critical",
            f"({kind('from')} = 'HT' AND {kind('to')} = 'LT') OR ({kind('from')} = 'LT' AND {kind('to')} = 'HT')",
            "HT and LT poles are not wired directly", "HT pole connected directly to an LT pole.", h, key="ht_lt")
        add("to_asset_id", "hierarchy", "critical",
            f"EXISTS (SELECT 1 FROM assets a WHERE a.id = t.from_asset_id AND a.asset_type_code = 'DISTRIBUTION_TRANSFORMER') AND {kind('to')} = 'HT'",
            "A DTC feeds LT poles", "A DTC feeds an HT pole.", h, key="dtc_ht")
        add("to_asset_id", "duplicate", "medium",
            'EXISTS (SELECT 1 FROM asset_connections d WHERE d.from_asset_id = t.from_asset_id AND d.to_asset_id = t.to_asset_id '
            'AND d.id <> t.id AND d."isDelete" IS NOT TRUE)',
            "One record per connection", "The same connection is recorded more than once.", "Identifier uniqueness", key="pair")
    return [r for r in R if r["column"] in cols]


def build(model: dict, table: str) -> list[dict]:
    info = model["tables"][table]
    cols = info["columns"]
    mapped = model["mapped"].get(table, {})
    rules = (_excel_rules(table, cols, mapped, live(table, cols)) + _geo_rules(table, cols) + _structure_rules(table, info, model["tables"])
             + _special_rules(table, cols) + _anomaly_rules(table, cols, live(table, cols)))
    seen = {}
    for r in rules:
        seen.setdefault(r["id"], r)
    return list(seen.values())
