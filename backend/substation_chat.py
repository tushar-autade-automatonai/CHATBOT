"""Substation questions backed by an explicit allowlist of station record fields."""
import re

from . import db, network, specialists

# All column identifiers are fixed here. Do not expose staff or free-text survey fields.
GROUPS = {
    "identity": (r"\b(?:code|active|status|subtype|type)\b|कोड|स्थिती", [
        ("code", "Code"), ("is_active", "Active record"), ("substation_subtype", "Subtype"),
        ("physical_status", "Physical status")]),
    "voltage": (r"\b(?:voltage|kv level|primary|secondary|ratio)\b|व्होल्टेज|विद्युतदाब", [
        ("voltage_level", "Voltage level"), ("voltage_primary_kv", "Primary voltage (kV)"),
        ("voltage_secondary_kv", "Secondary voltage (kV)")]),
    "capacity": (r"\b(?:capacity|mva|ratings?|power transformers?|transformers?)\b|क्षमता|रोहित्र", [
        ("capacity_mva", "Substation capacity"), ("no_of_power_transformers", "Power transformers"),
        ("transformer_ratings", "Transformer ratings")]),
    "place": (r"\b(?:district|taluka|village|where|located|address|location)\b|जिल्हा|तालुका|कुठे", [
        ("district", "District"), ("taluka", "Taluka"), ("village_name", "Village")]),
    "office": (r"\b(?:region|zone|circle|division|subdivision|office|bu)\b", [
        ("region", "Region"), ("zone", "Zone"), ("circle", "Circle"), ("division", "Division"),
        ("sub_division", "Subdivision"), ("bu", "Business unit"), ("operating_section_office", "Section office")]),
    "equipment": (r"\b(?:equipment|bays?|breakers?|switchgear|protection|earthing|control panel|switching)\b", [
        ("no_of_bays", "Bays"), ("breaker_type", "Breaker type"), ("switchgear_type", "Switchgear"),
        ("protection_scheme", "Protection scheme"), ("earthing_system", "Earthing"),
        ("control_panel_type", "Control panel"), ("switching_station", "Switching station")]),
    "dates": (r"\b(?:commission\w*|established|inspection|inspected|repair\w*|condition)\b|तपासणी", [
        ("commissioning_date", "Commissioned"), ("last_inspection_date", "Last inspection"),
        ("last_majar_repair_date", "Last major repair"), ("condition_rating", "Condition rating")]),
    "feeders": (r"\b(?:incoming|outgoing|spare) feeders?\b", [
        ("incoming_feeders_count", "Incoming feeders"), ("incoming_feeder_names", "Incoming feeder names"),
        ("outgoing_feeders_count", "Outgoing feeders"), ("spare_outgoing_feeders", "Spare outgoing feeders")]),
}
ORG = {"region", "zone", "circle", "division", "sub_division", "bu"}
COLUMNS = ", ".join("ss." + key for _, fields in GROUPS.values() for key, _ in fields if key not in ORG)
PROFILE = re.compile(r"\b(?:profile|overview|information|info|details?|summary|tell me about|describe)\b|माहिती|तपशील")
STATION = re.compile(r"\bsub[ -]?station\b|\bs/s\b|उपकेंद्र(?:ाची|ाचे|ाच्या|ात|ाला)?")
EXCLUDE = re.compile(r"\b(?:map|diagram|hierarchy|gis|coordinates|latitude|longitude|dtcs?|poles?|connections?|"
                     r"move|update|change|edit|delete|set|assign|undo|redo|compare|highest|lowest|most|least|"
                     r"all|each|every|substations|above|below|greater|more|less|over|under|between|filter)\b|नकाशा|फीडर|खांब")


def _lookup(target):
    # Preserve voltage prefixes and leading zeroes in codes. Ask about ties.
    return db.records("""
        SELECT id, name, code FROM sub_stations
        WHERE is_delete = 0 AND (lower(code) = :q OR lower(trim(name)) = :q
          OR regexp_replace(regexp_replace(lower(trim(name)), '^[0-9]+([.][0-9]+)?[ ]*kv[ ]*', ''),
                            '[ ]+(sub[ -]?station|s/s)$', '') = :q)
        ORDER BY (lower(code) = :q) DESC, name, id LIMIT 10""", {"q": target})


def _record(sid):
    rows = db.records(f"""
        SELECT ss.name, {COLUMNS}, rg.name AS region, zn.name AS zone, ci.name AS circle,
               dv.name AS division, sd.name AS sub_division, sd.bu_code AS bu
        FROM sub_stations ss
        LEFT JOIN regions rg ON rg.id = ss.region_id LEFT JOIN zones zn ON zn.id = ss.zone_id
        LEFT JOIN circles ci ON ci.id = ss.circle_id LEFT JOIN divisions dv ON dv.id = ss.division_id
        LEFT JOIN sub_divisions sd ON sd.id = ss.sub_division_id
        WHERE ss.id = :id AND ss.is_delete = 0""", {"id": sid})
    return rows[0] if rows else None


def _display(key, value):
    if value is None or not str(value).strip():
        return "Not recorded"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if key == "capacity_mva" and re.fullmatch(r"\d+(?:\.\d+)?", str(value).strip()):
        return f"{value} MVA"
    return str(value)


def _coverage(out):
    # Describe actual coverage without treating any record as fully verified.
    cols, rows, truncated = db.query("""
        SELECT name, code, voltage_primary_kv, breaker_type, district, count(*) OVER () AS matches
        FROM sub_stations WHERE is_delete = 0 AND voltage_primary_kv IS NOT NULL
        AND NULLIF(trim(breaker_type), '') IS NOT NULL AND NULLIF(trim(district), '') IS NOT NULL
        ORDER BY name, code""")
    out["evidence"] = specialists.evidence("Substation records", "PostgreSQL",
        ["Checked primary voltage, breaker type and district on non-deleted records"],
        [f"Show substation {row[1]} details" for row in rows[:2]])
    out["table"] = dict(columns=cols[:-1], rows=[row[:-1] for row in rows], truncated=truncated)
    if not rows:
        return "No substation has all three fields recorded (primary voltage, breaker type and district)."
    count = rows[0][-1]
    who = f"Only **{rows[0][0]}** ({rows[0][1]}) has" if count == 1 else f"**{count:,} substations** have"
    return f"{who} primary voltage, breaker type and district recorded together. Other stations may have partial records."


def answer(question, session, out):
    q = " ".join(question.lower().strip(" ?.।").split())
    if re.fullmatch(r"(?:(?:show|list) )?substation (?:data coverage|details|information)|"
                    r"which substations? (?:has|have|with) (?:full |detailed |complete )?(?:data|details|information)"
                    r"(?: (?:available|recorded|in (?:the )?(?:db|database)))?", q):
        return _coverage(out)
    if EXCLUDE.search(q.replace("pole factory", "")) or re.search(r"\bfeeders?\b", re.sub(GROUPS["feeders"][0], "", q)):
        return
    groups = [key for key, (pattern, _) in GROUPS.items() if re.search(pattern, q)]
    live = re.search(r"\b(?:live|real[ -]?time|current load|present load|loading|load|energized|outage|power factor|actual demand)\b", q)
    profile = PROFILE.search(q)
    if not (groups or profile or live):
        return
    ref = re.search(r"\b(?:this|that|its|the same|it)\b|या उपकेंद्र|त्याची", q)
    station = STATION.search(q)
    bare_profile = re.fullmatch(r"(?:show |give me )?(?:information|details|profile) (?:of|for|about) (.+)", q)
    if not station and not bare_profile and not (ref and session.get("station_profile")):
        return
    target = STATION.sub(" ", q)
    target = PROFILE.sub(" ", target)
    for key in groups:
        target = re.sub(GROUPS[key][0], " ", target)
    if live:
        target = target.replace(live[0], " ")
    target = re.sub(r"\b(?:what|which|where|when|how|many|there|is|are|was|does|has|have|of|at|in|for|on|the|a|an|"
                    r"show|give|me|please|provide|and|about|level|date|last|major|number|rated|installed|"
                    r"with|named|called|this|that|its|it|the same|technical|full|electrical|s)\b", " ", target)
    target = re.sub(r"किती|काय|आहेत|आहे|सांगा|दाखवा|त्याची|या ", " ", target)
    target = " ".join(target.strip(" :,'-").split())
    target = re.sub(r"^(\d+) kv\b", r"\1kv", target)
    if ref and not target:
        previous = session["ctx"].get("substation")
        if not previous or (not station and session.get("station_profile") != previous["id"]):
            return "Which substation do you mean? Please give its name or code."
        sid = previous["id"]
    elif target:
        matches = _lookup(target)
        if not matches:
            if not station:
                return
            return "I couldn't match that substation and field. Please use its exact name or code, for example **Capacity of substation 044211**."
        if len(matches) > 1:
            out["table"] = dict(columns=["Substation", "Code"], rows=[[x["name"], x["code"]] for x in matches], truncated=len(matches) == 10)
            return "Several substations match. Please specify the substation code."
        sid = matches[0]["id"]
    else:
        return "Please give the substation name or code, for example **Show Pannalalnagar substation details**."
    record = _record(sid)
    if not record:
        return "That substation record is no longer available. Please select another substation."
    name = record["name"]
    session["ctx"] = {"substation": {"id": sid, "name": name}}
    session["station_profile"] = sid
    out["evidence"] = specialists.evidence("Substation records", "PostgreSQL",
        [f"{name} · {record['code']}", "Non-deleted substation record", "Recorded values only"],
        ["What is its capacity?", "Show feeders in this substation", "Explain substation equipment"])
    if live:
        return f"**{name}** — I have no verified live telemetry for this request. The recorded capacity and active flag cannot confirm load, outages or energization."
    selected = groups or list(GROUPS)
    rows = [[label, _display(key, record.get(key))] for group in selected for key, label in GROUPS[group][1]]
    out["table"] = dict(columns=["Station field", "Recorded value"], rows=rows, truncated=False)
    head = f"**{name}** · {record['code']}"
    missing = [label for key, label in (("voltage_primary_kv", "primary voltage"), ("breaker_type", "breaker type"),
                                       ("district", "district")) if _display(key, record.get(key)) == "Not recorded"]
    if missing:
        head += "\n**Partial record** — missing " + ", ".join(missing) + "."
    if not groups:
        rows = rows[:1] + [row for row in rows[1:] if row[1] != "Not recorded"]
        out["table"]["rows"] = rows
        summary = network.substation_summary(sid)
        counts = " · ".join(f"{n:,} linked {label}" if n else f"No linked {label} recorded"
                            for n, label in ((summary["feeders"], "feeders"), (summary["dtcs"], "DTCs"),
                                             (summary["poles"]["total"], "poles")))
        return head + "\n" + counts + "\n" + " · ".join(f"{label}: **{_display(key, record.get(key))}**" for key, label in
                                         [("voltage_level", "Voltage"), ("capacity_mva", "Capacity"), ("district", "District")]) + "\nThe table shows populated station fields."
    return head + "\n" + "\n".join(f"{label}: **{value}**" for label, value in rows)
