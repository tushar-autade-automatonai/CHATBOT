"""Natural-language data-quality questions. Every figure in an answer comes from the engine's SQL."""
import re

from .. import db, specialists
from ..pole_conditions import _scope
from . import engine, model, rules as R

EDIT = re.compile(r"^(?:please )?(set|change|move|shift|update|delete|remove|add|assign|map|undo|redo|fix|correct|mark)\b")
WHY = re.compile(r"\bwhy\b.*\b(incorrect|wrong|invalid|an error|flagged|failed|missing|suspicious)\b")
GAP = re.compile(r"\bundocumented\b|\bnot documented\b|\b(columns?|attributes?)\b.*\bnot in (the )?(excel|data model|database|db)\b|"
                 r"\b(excel|data model)\b.*\bmissing (from|in) (the )?(database|db)\b")
ALL_ATTRS = re.compile(r"^(?:please )?(validate|check|verify|audit)\b.*\b(attributes?|columns?|fields?|table)\b")
INCORRECT = ("value", "format", "range", "geo", "consistency", "hierarchy", "reference")
CATEGORY = [
    (r"\bduplicat\w*", ("duplicate",)),
    (r"\b(parent[- ]child|hierarch\w*|relationships?|foreign[- ]key|referen\w+|mapping|mapped|belongs? to|inconsisten\w*)\b",
     ("hierarchy", "reference", "consistency")),
    (r"\b(data types?|formats?)\b", ("format",)),
    (r"\b(missing|incomplete|blank|empty|not filled)\b", ("missing",)),
    (r"\b(latitude|longitude|coordinates|gps|geograph\w*)\b", ("geo", "consistency")),
    (r"\b(data model|excel)\b", ("value", "format", "range", "missing")),
    (r"\b(incorrect|wrong|invalid|errors?|anomal\w*|suspicious)\b", INCORRECT + ("anomaly",)),
]
SHOWN = 100
# the question must be about finding problems ("show the hierarchy of X" is not)
PROBLEM = re.compile(r"\b(missing|incomplete|blank|empty|not filled|incorrect|wrong|invalid|errors?|duplicat\w*|inconsisten\w*|validat\w*|"
                     r"verify|check|audit|not follow|do not match|don't match|suspicious)\b")
# questions the network commands already answer (spans, one-attribute counts, the attribute validation report)
ELSEWHERE = re.compile(r"\b(images?|photos?|pictures?|orphan\w*|connectivity|network|score|cut points?|tree|encroach\w*|spans?|overlap\w*)\b|"
                       r"^(how many|count)\b|^check missing attributes\b")


def _table_words():
    m = model.load()
    words = {w: t for t, ws in m["config"].get("table_words", {}).items() for w in ws}
    for t in engine.tables(m):
        words.setdefault(t, t)
        words.setdefault(t.replace("_", " "), t)
    return words


def _find_tables(q):
    """Tables named in the question, in order of appearance (longest phrase wins where they overlap)."""
    hits, taken = [], []
    for word, table in sorted(_table_words().items(), key=lambda kv: -len(kv[0])):
        for m in re.finditer(rf"\b{re.escape(word)}\b", q):
            if not any(a < m.end() and m.start() < b for a, b in taken):
                taken.append(m.span())
                hits.append((m.start(), table))
    return list(dict.fromkeys(t for _, t in sorted(hits)))


def _find_columns(q, table):
    """Column names (or Excel attribute names) written in the question."""
    if re.search(r"\bnins?\b", q):
        return ["nin"]
    if re.search(r"\b(latitude|longitude|coordinates|gps)\b", q):
        return ["latitude", "longitude", "location_code_x", "location_code_y"]
    m = model.load()
    names = {}
    for t in ([table] if table else engine.tables(m)):
        for c in m["tables"][t]["columns"]:
            names.setdefault(c.replace("_", " "), set()).add(c)
        for c, a in m["mapped"].get(t, {}).items():
            names.setdefault(a["attribute"].lower(), set()).add(c)
    if table and re.search(r"\bcodes?\b", q):
        for c in ("code", "dtc_code"):
            if c in m["tables"][table]["columns"]:
                return [c]
    skip = set(_table_words()) | {"id", "name", "type", "status", "source", "condition", "attribute", "value"}
    for name in sorted(names, key=len, reverse=True):
        if len(name) > 3 and name not in skip and re.search(rf"\b{re.escape(name)}s?\b", q):
            return sorted(names[name])
    return []


def _place(q, session, resolve):
    """(filters, label, error) for '... in <name> substation/feeder'. The phrase is removed from the question."""
    m = re.search(r"\b(?:in|for|of|under|to|at|from) (?:the )?([a-z0-9 .\-]+?) (sub[- ]?station|feeder)\b", q)
    if not m or re.fullmatch(r"(a|an|any|each|every|all|another|the|that|wrong|incorrect|different|particular|its)(\b.*)?", m[1]):
        return q, {}, "", None
    kind = "feeder" if m[2] == "feeder" else "substation"
    name = re.sub(r"(\d+)\s+kv\b", r"\1kv", m[1])
    found, entity, error = _scope(f"{name} {kind}", session["ctx"], resolve)
    if error:
        return q, {}, "", error
    session["ctx"] = {found: {"id": entity["id"], "name": entity["name"]}}
    return (q[:m.start()] + q[m.end():]).strip(), {found: entity["id"]}, f"{entity['name']} {found}", None


def _evidence(out, steps):
    out["evidence"] = specialists.evidence("Data validation", "PostgreSQL + Excel data model", steps,
                                           ["Why is this value incorrect?", "Validate all columns of pole_asset", "Which columns are not documented?"])


def _why(q, session, out):
    last = session.get("dq_last")
    if not last:
        return None
    wanted = re.search(r"\b(\d+)\b", q)
    item = next((r for r in last if wanted and str(r["record_id"]) == wanted[1]), None if wanted else last[0])
    if not item:
        return "That record was not in the last validation result. Ask about one of the record IDs listed there."
    m = model.load()
    a = m["mapped"].get(item["table"], {}).get(item["attribute"])
    lines = [f"**{item['table']}.{item['attribute']}**, record **{item['record_id']}**" + (f" ({item['record']})" if item["record"] else ""),
             f"Actual value: **{item['value'] if item['value'] not in (None, '') else 'empty'}**",
             f"Expected: {item['expected']}",
             f"Why it failed: {item['reason']}",
             f"Rule comes from: {item['source']}"]
    if a:
        lines.append(f"Excel definition: {a['attribute']} · {'mandatory' if a['mandatory'] else 'optional'}"
                     + (f" · {a['description']}" if a["description"] else "") + (f" · domain: {a['domain']}" if a["domain"] else ""))
    else:
        lines.append("The Excel does not describe this column.")
    if not item["confirmed"]:
        lines.append("This is a **suspicious** value that needs review, not a confirmed error.")
    if item.get("suggestion"):
        lines.append(f"Suggested correction (not applied): {item['suggestion']}")
    _evidence(out, ["Explained a finding from the previous answer"])
    return "\n".join(lines)


def _gap(out):
    g = engine.schema_gap()
    rows = [["In Excel, not in database", x["table"], x["attribute"]] for x in g["missing_in_database"]]
    rows += [["In database, not in Excel", x["table"], x["column"]] for x in g["undocumented_columns"]]
    rows += [["Excel sheet with no table", "-", x["sheet"]] for x in g["unmapped_sheets"]]
    out["table"] = dict(columns=["Gap", "Table", "Attribute / column"], rows=rows[:500], truncated=len(rows) > 500)
    _evidence(out, [f"Compared {g['excel_attributes']:,} Excel attributes with the live schema"])
    return (f"**{g['mapped']:,}** of {g['excel_attributes']:,} Excel attributes map to a database column.\n"
            f"• {len(g['missing_in_database']):,} Excel attributes have no column\n"
            f"• {len(g['undocumented_columns']):,} columns are not documented in the Excel\n"
            + ("".join(f"\n**Conflict:** {c}" for c in g["conflicts"])))


def _attributes(table, filters, place, session, out):
    rows = engine.attributes(table, filters)
    total = engine.table_counts(table, filters)["total"]
    out["table"] = dict(columns=["Attribute", "Excel attribute", "Mandatory", "Missing", "Invalid", "Status"],
                        rows=[[r["column"], r["attribute"] or "-", "-" if r["mandatory"] is None else "Yes" if r["mandatory"] else "No",
                               r["missing"], r["invalid"], r["status"]] for r in rows], truncated=False)
    _evidence(out, [f"Checked {len(rows)} columns of {table}"])
    unclear = sum(1 for r in rows if r["status"] != "Checked")
    lacking = sum(1 for r in rows if r["mandatory"] and r["missing"])
    return (f"**{table}**{' in ' + place if place else ''}: {total:,} records, {len(rows)} attributes.\n"
            f"• {lacking} mandatory attributes have missing values\n"
            f"• {sum(r['invalid'] or 0 for r in rows):,} invalid values or failed checks\n"
            f"• {unclear} attributes need clarification (the Excel gives no checkable rule)")


def _findings(cats, tables, columns, filters, place, severity, session, out):
    s = engine.summary(filters, tables or None, columns or None, list(cats), severity)
    found = s["findings"]
    checked = sum(t["records"] for t in s["tables"])
    what = ", ".join(tables) if tables else "all tables"
    head = f"Checked **{checked:,} records** in {what}{' for ' + place if place else ''}" + (f" ({', '.join(columns)})" if columns else "") + "."
    _evidence(out, [f"Ran {sum(t['rules'] for t in s['tables']):,} rules"])
    if not found:
        session["dq_last"] = []
        return head + "\nNo findings for this question."
    rows, budget = [], SHOWN
    for f in found:
        if budget <= 0:
            break
        take = min(budget, 100 if len(found) == 1 else max(5, SHOWN // len(found)))
        got = engine.records(f["id"], filters, 1, take)["rows"]
        rows += got
        budget -= len(got)
    session["dq_last"] = rows
    confirmed = sum(f["count"] for f in found if f["confirmed"])
    review = sum(f["count"] for f in found if not f["confirmed"])
    lines = [head, f"**{confirmed:,} confirmed errors**" + (f" and {review:,} values to review" if review else "") + f" across {len(found)} checks:"]
    lines += [f"• {f['severity'].title()} · {f['table']}.{f['column']}: **{f['count']:,}** – {f['reason']}" for f in found[:8]]
    if len(found) > 8:
        lines.append(f"• …and {len(found) - 8} more checks (see the Data Quality tab).")
    out["table"] = dict(columns=["Table", "Attribute", "Record ID", "Existing value", "Expected / rule", "Error type", "Severity", "Substation", "Feeder"],
                        rows=[[r["table"], r["attribute"], r["record_id"], r["value"], r["expected"], r["error_type"], r["severity"].title(),
                               r["substation"], r["feeder"]] for r in rows], truncated=confirmed + review > len(rows))
    lines.append("Ask **why is record <ID> incorrect?** for the rule behind any row.")
    return "\n".join(lines)


# "poles not having pole category value", "DTCs without make", "substations with no district"
ABSENT = re.compile(r"(?:please )?(?:(?:show|list|find|get|give|count|how many|number of)(?: me)? )?(?:all )?(?:the )?(?P<table>.+?) "
                    r"(?:(?:that|which) )?(?:are )?(?:not having|without|with no|having no|have no|do not have|don't have|missing|lacking) "
                    r"(?:(?:a|an|any|the) )?(?P<attr>.+?)(?: values?)?")
NETWORK_COMMAND = {"nin", "latitude", "longitude"}      # these already have their own answer with a map


def _column(table, words):
    """The column meant by 'pole category' / 'polecategory' / the Excel attribute name."""
    m = model.load()
    wanted = model.norm(words)
    names = {model.norm(a["attribute"]): c for c, a in m["mapped"].get(table, {}).items()}
    names.update({model.norm(c): c for c in m["tables"][table]["columns"]})
    return names.get(wanted)


def _absent(q, session, out, resolve):
    q, filters, place, error = _place(q, session, resolve)
    m = ABSENT.fullmatch(q)
    if not m:
        return None
    table = _table_words().get(m["table"])
    column = table and _column(table, m["attr"])
    if not column or column in NETWORK_COMMAND:
        return None
    if error:
        return error
    info = model.load()["tables"][table]["columns"]
    found = engine.scope(table, filters)
    if found is None:
        return f"I can't filter {table} by that level."
    where = f"{R.live(table, info)} AND {found[0]}"
    total, n = db.query(f"SELECT count(*), count(*) FILTER (WHERE {R.blank(column)}) FROM {R.q(table)} t WHERE {where}", found[1], 1)[1][0]
    labels = [c for c in ("nin", "code", "dtc_code", "name", "dtc_name") if c in info][:2]
    if n:
        cols, rows, truncated = db.query(f"SELECT {', '.join(['t.id'] + [f't.{R.q(c)}' for c in labels])} FROM {R.q(table)} t "
                                         f"WHERE {where} AND {R.blank(column)} ORDER BY t.id", found[1])
        out["table"] = dict(columns=cols, rows=rows, truncated=truncated)
    a = model.load()["mapped"].get(table, {}).get(column)
    _evidence(out, [f"Counted blank values of {table}.{column}"])
    text = f"**{n:,} of {total:,}** {m['table']}{' in ' + place if place else ''} have no **{column.replace('_', ' ')}**."
    if not n:
        text += " Every record has a value."
    if a:
        text += f"\nThe Excel marks '{a['attribute']}' as **{'mandatory' if a['mandatory'] else 'optional'}**."
    return text


def answer(message, session, out, resolve):
    q = " ".join(message.lower().strip(" ?.!").split())
    if EDIT.match(q):
        return None
    if model.model_path():
        text = _absent(q, session, out, resolve)
        if text:
            return text
    if WHY.search(q):
        return _why(q, session, out) if model.model_path() else None
    cats = next((c for pattern, c in CATEGORY if re.search(pattern, q)), None)
    listing = ALL_ATTRS.match(q)
    gap = GAP.search(q)
    if not (gap or (cats or listing) and PROBLEM.search(q)) or not model.model_path():
        return None
    if ELSEWHERE.search(q):
        return None
    if gap:
        return _gap(out)
    q, filters, place, error = _place(q, session, resolve)
    if error:
        return error
    tables = _find_tables(q)
    subject = tables[0] if tables else None
    if cats and "hierarchy" in cats and len(tables) > 1 and re.search(r"\b(relationships?|hierarch\w*)\b", q):
        subject = None
    columns = _find_columns(q, subject)
    everything = re.search(r"\b(database|db|all tables|data model|excel|records?|every table)\b", q)
    if not (subject or columns or everything or filters or (cats and "hierarchy" in cats)):
        return None
    if re.search(r"\bparticular substation\b", q) and not filters:
        return "Which substation? For example **Validate all attributes in Pannalalnagar substation**."
    if listing and not columns:
        if subject and subject != "sub_stations" or (subject and not filters):
            return _attributes(subject, filters, place, session, out)
        cats = INCORRECT + ("missing", "duplicate")
    if not cats:
        cats = INCORRECT + ("missing", "duplicate")
    if subject is None and columns:
        m = model.load()
        tables = [t for t in engine.tables(m) if any(c in m["tables"][t]["columns"] for c in columns)]
    else:
        tables = [subject] if subject else []
    if columns == ["nin"] and "missing" not in cats and "duplicate" not in cats:
        cats = ("format", "duplicate", "value")
    severity = next((s for s in R.SEVERITIES[:4] if re.search(rf"\b{s}\b", q)), None)
    return _findings(cats, tables, columns, filters, place, severity, session, out)
