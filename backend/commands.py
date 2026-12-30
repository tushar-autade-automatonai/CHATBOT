"""Natural-language commands for editing, undo/redo/history and network/GIS analysis.

Parsing is deterministic (regular expressions) so a command is never guessed. When an edit request cannot be parsed,
the local model may be asked to turn it into a structured command, which then goes through the SAME validation and
preview. Nothing is ever written from chat without the user confirming the preview ("yes" or the Confirm button),
and the confirming user must hold the Editor/Administrator role.

handle(message, session, user, out) returns answer text, or None when the message is not one of these commands
(the regular question-answering engine then handles it)."""
import json
import logging
import re

import httpx
from fastapi import HTTPException

from . import auth, config, db, edits, gis_analysis, graph, local_llm, network as net, topology, validation, writedb

log = logging.getLogger("msedcl.commands")

NUM = r"(-?\d{1,3}(?:\.\d+)?)"
IDENT = r"((?:asset\s*(?:id)?\s*#?\d+)|[A-Za-z0-9#][\w/#.-]*)"            # "asset 1234" or a NIN / pole number / code
KIND_WORD = r"(pole|ht pole|lt pole|dtc|transformer|asset|substation|sub-station)"
YES = re.compile(r"^\s*(yes|y|yeah|yep|confirm(ed)?|apply( it| the change)?|go ahead|proceed|ok(ay)?|do it|save( it)?|हो|होय|हां)\s*[.!]*\s*$", re.I)
NO = re.compile(r"^\s*(no|n|nope|cancel|abort|stop|don'?t|discard|नाही|नको)\s*[.!]*\s*$", re.I)
EDIT_VERB = re.compile(r"\b(change|update|set|move|shift|relocate|correct|fix|modify|assign|map|remap|transfer|mark|edit|replace|reposition)\b", re.I)


def _tbl(cols, rows, trunc=False):
    return {"columns": cols, "rows": rows, "truncated": trunc}


def _fmt(v):
    return "∅" if v is None else str(v)


def _preview_text(p: dict, user: dict) -> str:
    if p.get("blocked"):
        return f"⚠️ {p['blocked']}"
    lines = [f"**Proposed change — not saved yet.**", p["summary"],
             f"{p['row_count']} database row(s), {p['field_changes']} field change(s)" + (" · **bulk operation** (a backup copy of every row is kept)" if p["bulk"] else "")]
    for w in p["warnings"]:
        lines.append(f"⚠️ {w}")
    if not auth.allowed(user, p["needs_role"]):
        lines.append(f"🔒 Saving this needs the **{'Administrator' if p['needs_role'] == 'admin' else 'Editor'}** role — sign in (top right) "
                     f"and reply **yes**, or ask a user with that role.")
    else:
        lines.append("Reply **yes** to apply or **no** to cancel (valid for 15 minutes). Every change can be undone.")
    return "\n".join(lines)


def _preview(out, session, p, user):
    out["pending"] = p
    out["table"] = _tbl(["asset id", "what", "field", "current value", "new value"],
                        [[c["asset_id"], c["label"], c["field"], _fmt(c["old"]), _fmt(c["new"])] for c in p["changes"][:300]],
                        p["changes_truncated"] or len(p["changes"]) > 300)
    if p.get("pending_id"):
        session["pending"] = p["pending_id"]
    if p.get("map") and p["map"].get("asset_id"):
        a = graph.get().nodes.get(p["map"]["asset_id"])
        if a and a.get("substation_id"):
            out["map"] = {"substation_id": a["substation_id"], "focus_asset_id": p["map"]["asset_id"], "name": "proposed change", "proposed": True,
                          "compare": p["map"] if p["map"].get("after") else None}
    return _preview_text(p, user)


def _http_msg(e: HTTPException):
    d = e.detail
    if isinstance(d, dict):
        msg = d.get("message", "")
        rows = d.get("stale") or d.get("conflicts") or []
        if rows:
            msg += "\n" + "\n".join(f"• {r['label'] or r['table'] + ' #' + str(r['row_id'])}: " +
                                    "; ".join(f"{c} is now {_fmt(v['found'])} (expected {_fmt(v['expected'])})" for c, v in r["changed"].items())
                                    for r in rows[:10])
        return msg
    return str(d)


# ------------------------------------------------------------------------------------------------ targets
def _pick_pole(ident, out):
    """Exactly one pole or an explanation. Never picks among several matches."""
    rows = edits.find_poles(ident)
    if len(rows) == 1:
        return rows[0], None
    if not rows:
        return None, f"No live pole matches **{ident}** exactly (NIN, pole number, PL number or asset id). Nothing was changed."
    out["table"] = _tbl(["asset id", "NIN", "pole no", "kind", "substation", "feeder", "DTC", "lat", "lon"],
                        [[r["asset_id"], r["nin"], r["pole_no"], r["kind"], r["substation"], r["feeder"], r["dtc"], r["lat"], r["lon"]] for r in rows])
    return None, (f"**{len(rows)}{'+' if len(rows) >= 25 else ''} poles** match **{ident}** (NINs and pole numbers repeat in this database), "
                  f"so I changed nothing. Repeat the request with the asset id, e.g. *pole asset {rows[0]['asset_id']}*.")


def _pick_dtc(ident, out):
    rows = edits.find_dtcs(ident)
    if len(rows) == 1:
        return rows[0], None
    if not rows:
        return None, f"No live DTC matches **{ident}** (code, NIN, exact name or id). Nothing was changed."
    out["table"] = _tbl(["DTC id", "name", "code", "feeder", "substation"], [[r["id"], r["name"], r["code"], r["feeder"], r["substation"]] for r in rows])
    return None, f"{len(rows)} DTCs match **{ident}**; repeat with the DTC id (e.g. *DTC #{rows[0]['id']}*)."


def _pick_feeder(ident, out):
    rows = edits.find_feeders(ident)
    if len(rows) == 1:
        return rows[0], None
    if not rows:
        return None, f"No live feeder matches **{ident}**."
    out["table"] = _tbl(["feeder id", "name", "code", "substation"], [[r["id"], r["name"], r["code"], r["substation"]] for r in rows])
    return None, f"{len(rows)} feeders match **{ident}**; repeat with the feeder code or id."


def _asset_for(kind, ident, out):
    """Asset id for a location change of a pole / DTC / substation / any asset."""
    k = kind.lower()
    if "pole" in k:
        p, err = _pick_pole(ident, out)
        return (p["asset_id"], f"{p['kind']} pole {p['nin']}") if p else (None, err)
    if k in ("dtc", "transformer"):
        d, err = _pick_dtc(ident, out)
        if not d:
            return None, err
        a = edits.dtc_asset(d["id"])
        return (a, f"DTC {d['name']}") if a else (None, f"DTC {d['name']} has no transformer asset, so it has no location to change.")
    if k.startswith("sub"):
        hits = net.resolve("substation", ident)
        rows = db.records("""SELECT ss.id, ss.name, a.id AS asset_id FROM sub_stations ss JOIN assets a ON a.nin = ss.code AND a.asset_type_code = 'SUB_STATION'
                             AND a."isDelete" IS NOT TRUE WHERE ss.is_delete = 0 AND (upper(ss.code) = upper(:q) OR ss.id = ANY(:ids))""",
                          {"q": ident, "ids": [h["id"] for h in hits if h["score"] >= 0.8][:3]})
        if len(rows) == 1:
            return rows[0]["asset_id"], f"substation {rows[0]['name']}"
        return None, f"Could not identify exactly one substation from **{ident}** (give its code)."
    m = re.fullmatch(r"#?(\d+)", ident.strip())
    if m and edits.asset_row(int(m.group(1))):
        return int(m.group(1)), f"asset {m.group(1)}"
    return None, f"No asset with id **{ident}**."


# ------------------------------------------------------------------------------------------------ edit commands
def _coords(text):
    lat = re.search(r"\blat(?:itude)?\s*(?:to|=|:|as|is|of)?\s*" + NUM, text, re.I)
    lon = re.search(r"\b(?:lon|lng|long|longitude)\s*(?:to|=|:|as|is|of)?\s*" + NUM, text, re.I)
    if lat or lon:
        return (float(lat.group(1)) if lat else None, float(lon.group(1)) if lon else None)
    m = re.search(r"\bto\s*\(?\s*(-?\d{1,2}\.\d+)\s*[, ]\s*(-?\d{1,3}\.\d+)\s*\)?", text)
    if m:
        return float(m.group(1)), float(m.group(2))
    return None


def _target(text):
    """(kind word, identifier) of the asset a sentence is about."""
    m = re.search(r"\b(?:pole|asset)\s+asset\s*(?:id)?\s*#?(\d+)\b", text, re.I)
    if m:
        return "pole", f"asset {m.group(1)}"
    m = re.search(r"\b" + KIND_WORD + r"\s+(?:no\.?|number|num|id|nin|code|#)?\s*:?\s*" + IDENT, text, re.I)
    if not m:
        return None, None
    ident = m.group(2).rstrip(".,;:")
    if ident.lower() in ("latitude", "longitude", "lat", "lon", "location", "position", "to", "at", "the", "of", "coordinates", "gps"):
        return None, None
    if "pole" in m.group(1).lower() or m.group(1).lower() == "asset":
        if not re.search(r"\d", ident):          # pole identifiers (NIN, number, PL123, asset id) always contain a digit
            return None, None
    return m.group(1), ident


def _pole_move(text, session, user, out):
    """Open the map editor, or preview a measured displacement from the stored GPS point."""
    q = " ".join(text.strip(" .!?").split())
    if re.fullmatch(r"(?:how (?:can|do) i |help )?(?:move|drag|relocate|reposition) (?:a |the )?poles?(?: on (?:the )?(?:gis )?map)?", q, re.I):
        return ("Select a pole on the **GIS map**, choose **Move pole**, drag the yellow marker and review the preview. "
                "Choose **Confirm & save** or **Cancel**. Use **Undo** to restore a saved change.\n"
                "Try **Move pole asset 68 on map** or **Shift pole asset 68 by 5 metres east**. Replace 68 with your asset ID.")
    match = re.fullmatch(
        r"(?:please )?(?:move|shift|drag|relocate|reposition|change the position of) (?:the )?"
        r"(?:ht |lt )?pole " + IDENT +
        r"(?: (?:by )?(\d{1,7}(?:\.\d+)?)\s*(?:metres?|meters?|m) (?:towards? )?"
        r"(north|south|east|west|north[ -]?east|north[ -]?west|south[ -]?east|south[ -]?west))?"
        r"(?: on (?:the )?(?:gis )?map)?", q, re.I)
    if not match or not re.search(r"\d", match[1]):
        return None
    pole, error = _pick_pole(match[1], out)
    if error:
        return error
    aid = pole["asset_id"]
    if not match[2]:
        out["map"] = {"substation_id": pole["substation_id"], "focus_asset_id": aid,
                      "name": f"Move pole #{aid}", "move_pole": True}
        return (f"Open **Move pole #{aid} on map** and drag the yellow marker. "
                "Review the new position before saving. You can cancel or undo a saved move.")
    if pole["lat"] is None or pole["lon"] is None or (pole["lat"], pole["lon"]) == (0, 0):
        return "This pole has no recorded position. Give both latitude and longitude."
    distance = float(match[2])
    if distance <= 0:
        return "Give a distance greater than zero metres."
    direction = re.sub(r"[ -]", "", match[3].lower())
    bearing = ("north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest").index(direction) * 45
    lat, lon = edits.destination(pole["lat"], pole["lon"], distance, bearing)
    plan = edits.plan_move(aid, lat, lon, request_text=text, source="chat", user=user)
    if plan.get("map", {}).get("before") != [pole["lat"], pole["lon"]]:
        edits.cancel(plan.get("pending_id"))
        return "The pole position changed. Request a new preview."
    return _preview(out, session, plan, user)


def _move(text, session, user, out):
    if not re.search(r"\b(move|shift|relocate|reposition|change|update|set|correct|fix)\b", text, re.I):
        return None
    if not re.search(r"\b(lat|latitude|lon|lng|longitude|location|position|coordinates?|gps|move|shift|relocate|reposition)\b", text, re.I):
        return None
    c = _coords(text)
    kind, ident = _target(text)
    if not c or not kind:
        return None
    aid, label = _asset_for(kind, ident, out)
    if not aid:
        return label
    a = edits.asset_row(aid)
    lat = c[0] if c[0] is not None else a["lat"]
    lon = c[1] if c[1] is not None else a["lon"]
    if lat is None or lon is None:
        return f"{label} has no recorded position; give both latitude and longitude."
    p = edits.plan_move(aid, lat, lon, request_text=text, source="chat", user=user)
    return _preview(out, session, p, user)


def _set_attr(text, session, user, out):
    # "set <field> of pole X to V" | "change pole X <field> to V" | "mark pole X as cut point"
    m = re.search(r"\b(?:set|change|update|correct|fix|modify|edit|make)\s+(?:the\s+)?([a-z_][\w ]{1,40}?)\s+(?:of|for|on)\s+(?:the\s+)?"
                  + KIND_WORD + r"\s+(?:no\.?|number|id|nin|code|#)?\s*" + IDENT + r"\s+(?:to|=|as|into)\s+(.+?)\s*$", text, re.I)
    if m:
        field, kind, ident, value = m.group(1), m.group(2), m.group(3).rstrip(".,;:"), m.group(4)
    else:
        m = re.search(r"\b(?:set|change|update|correct|fix|modify|edit)\s+(?:the\s+)?" + KIND_WORD + r"\s+(?:no\.?|number|id|nin|code|#)?\s*"
                      + IDENT + r"(?:'s|s)?\s+([a-z_][\w ]{1,40}?)\s+(?:to|=|as|into)\s+(.+?)\s*$", text, re.I)
        if m:
            kind, ident, field, value = m.group(1), m.group(2).rstrip(".,;:"), m.group(3), m.group(4)
        else:
            m = re.search(r"\bmark\s+" + KIND_WORD + r"\s+(?:no\.?|number|id|nin|#)?\s*" + IDENT + r"\s+as\s+(?:an?\s+)?(not\s+)?(cut ?point|end ?point|tree encroachment|maintenance required|guarded|earthed)\s*$", text, re.I)
            if not m:
                return None
            kind, ident = m.group(1), m.group(2).rstrip(".,;:")
            field = {"cut": "cut_point", "end": "end_point", "tre": "tree_encroachment", "mai": "maintenance_required", "gua": "guarding", "ear": "earth"}[m.group(4)[:3].lower()]
            value = "false" if m.group(3) else "true"
    if re.search(r"\b(lat|latitude|lon|lng|longitude|location|position|coordinates)\b", field, re.I):
        return None
    if re.search(r"\b(feeder|dtc|substation)\b", field, re.I) and not re.search(r"(_|name|code)", field):
        return None                          # "change feeder of dtc X to Y" is a mapping change
    value = value.strip().strip(".").strip("'\"“”")
    k = kind.lower()
    if "pole" in k:
        p, err = _pick_pole(ident, out)
        if not p:
            return err
        plan = edits.plan_set_attribute("pole", p["asset_id"], {field.strip(): value}, request_text=text, source="chat", user=user)
    elif k in ("dtc", "transformer"):
        d, err = _pick_dtc(ident, out)
        if not d:
            return err
        plan = edits.plan_set_attribute("dtc", d["id"], {field.strip(): value}, request_text=text, source="chat", user=user)
    else:
        return "Attributes can be changed on poles and DTCs."
    return _preview(out, session, plan, user)


def _bulk(text, session, user, out):
    m = re.search(r"\b(?:set|change|update|mark|correct|fill)\s+(?:the\s+)?([a-z_][\w ]{1,40}?)\s+(?:to|=|as)\s+(.+?)\s+for\s+(?:all\s+|every\s+|each\s+)?(?:the\s+)?"
                  r"(?:(ht|lt)\s+)?poles?\s+(?:in|of|under|on)\s+(?:the\s+)?(.+?)(?:\s+(?:where|if|when|with)\s+(?:the\s+)?([a-z_][\w ]{1,40}?)\s+(?:is|=|are)\s+(.+?))?\s*$",
                  text, re.I)
    if not m:
        return None
    field, value, pk, scope_txt, wfield, wval = m.groups()
    scope_txt = scope_txt.strip().rstrip(".")
    kind = "dtc" if re.search(r"\b(dtc|transformer)\b", scope_txt, re.I) else "feeder" if re.search(r"\bfeeder\b", scope_txt, re.I) else \
        "substation" if re.search(r"\b(sub[- ]?station|s/s)\b", scope_txt, re.I) else None
    name = re.sub(r"\b(the|dtc|transformer|feeder|sub[- ]?station|s/s)\b", " ", scope_txt, flags=re.I).strip()
    if kind == "feeder" or (kind is None and edits.find_feeders(name)):
        f, err = _pick_feeder(name, out)
        if not f:
            return err
        sk, sid, sname = "feeder", f["id"], f["name"]
    elif kind == "dtc":
        d, err = _pick_dtc(name, out)
        if not d:
            return err
        sk, sid, sname = "dtc", d["id"], d["name"]
    else:
        hits = net.resolve("substation", name)
        if not hits or hits[0]["score"] < 0.6:
            return f"Could not identify the substation/feeder/DTC **{scope_txt}**."
        sk, sid, sname = "substation", hits[0]["id"], hits[0]["name"]
    only_if = None
    if wfield:
        wcol, _ = edits.resolve_field("pole_asset", wfield)
        fcol, _ = edits.resolve_field("pole_asset", field)
        if wcol and fcol and wcol != fcol:
            return f"A bulk update can only be conditioned on the same field ({fcol}); “where {wfield} …” is not supported."
        only_if = "missing" if re.fullmatch(r"(missing|empty|blank|null|none|not set|not recorded)", wval.strip().strip("."), re.I) else wval.strip().strip(".")
    plan = edits.plan_bulk_set(sk, sid, sname, field.strip(), value.strip().strip("'\"“”"), (pk or "").upper() or None, only_if,
                               request_text=text, source="chat", user=user)
    return _preview(out, session, plan, user)


def _mapping(text, session, user, out):
    m = re.search(r"\b(?:map|assign|move|shift|transfer|connect|attach|change)\s+(?:the\s+)?(?:feeder\s+of\s+)?(dtc|transformer)\s+(?:no\.?|id|code|#)?\s*"
                  r"(.+?)\s+(?:to|under|onto|into)\s+(?:the\s+)?(?:feeder\s+)?(.+?)(?:\s+feeder)?\s*$", text, re.I)
    if m and re.search(r"\bfeeder\b", text, re.I):
        d, err = _pick_dtc(m.group(2).strip(), out)
        if not d:
            return err
        f, err = _pick_feeder(m.group(3).strip(), out)
        if not f:
            return err
        return _preview(out, session, edits.plan_map_dtc_feeder(d["id"], f["id"], request_text=text, source="chat", user=user), user)
    m = re.search(r"\b(?:map|assign|move|shift|transfer|attach|change)\s+(?:the\s+)?(?:(?:dtc|feeder)\s+of\s+)?(?:ht\s+|lt\s+)?pole\s+(?:no\.?|number|id|nin|#)?\s*"
                  + IDENT + r"\s+(?:to|under|onto|into)\s+(?:the\s+)?(dtc|transformer|feeder)\s+(.+?)\s*$", text, re.I)
    if m:
        p, err = _pick_pole(m.group(1).rstrip(".,"), out)
        if not p:
            return err
        if m.group(2).lower() == "feeder":
            f, err = _pick_feeder(m.group(3), out)
            if not f:
                return err
            plan = edits.plan_map_pole(p["asset_id"], feeder_id=f["id"], request_text=text, source="chat", user=user)
        else:
            d, err = _pick_dtc(m.group(3), out)
            if not d:
                return err
            plan = edits.plan_map_pole(p["asset_id"], dtc_id=d["id"], request_text=text, source="chat", user=user)
        return _preview(out, session, plan, user)
    return None


def _remove_conn(text, session, user, out):
    m = re.search(r"\b(?:remove|delete|drop|clean ?up|fix)\s+(?:the\s+)?duplicate\s+connections?(?:\s+(?:in|of|for|under)\s+(.+?))?\s*$", text, re.I)
    if m:
        kind, sid, name = _scope(m.group(1) or "", session)
        g = graph.get()
        S = graph.scope_nodes(g, kind, sid or 0)
        extra = [i for (a, b), ids in g.pairs.items() if len(ids) > 1 and a in S and b in S for i in sorted(ids)[1:]]
        if not extra:
            return f"No duplicate connection records in {name}."
        plan = edits.plan_remove_connections(extra, f"duplicate records in {name} (the oldest record of each pair is kept)", request_text=text, source="chat", user=user)
        return _preview(out, session, plan, user)
    m = re.search(r"\b(?:remove|delete)\s+connections?\s+(?:record\s+)?(?:id\s+)?#?(\d+(?:\s*,\s*#?\d+)*)\s*$", text, re.I)
    if m:
        ids = [int(x) for x in re.findall(r"\d+", m.group(1))]
        return _preview(out, session, edits.plan_remove_connections(ids, "requested in chat", request_text=text, source="chat", user=user), user)
    return None


def _llm_edit(text, session, user, out):
    """Unparsed edit request: let the local model map it to a structured command (then validated + previewed as usual)."""
    if config.LLM_PROVIDER != "ollama" or not local_llm.available():
        return None
    prompt = ("Convert the user's request into JSON for an electricity-network editing tool. Output ONLY JSON, no text.\n"
              'Schemas: {"action":"move","kind":"pole|dtc|substation","target":"<identifier exactly as written>","lat":<number|null>,"lon":<number|null>}\n'
              '{"action":"set","kind":"pole|dtc","target":"<identifier>","field":"<field name>","value":"<value>"}\n'
              '{"action":"map_dtc_feeder","target":"<dtc>","feeder":"<feeder>"}\n{"action":"map_pole","target":"<pole>","dtc":"<dtc or null>","feeder":"<feeder or null>"}\n'
              '{"action":"none"} if it is not an edit of one asset.\nRequest: ' + text)
    try:
        r = httpx.post(f"{config.OLLAMA_URL}/api/generate", timeout=config.OLLAMA_TIMEOUT_S,
                       json={"model": config.OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json", "keep_alive": "30m",
                             "options": {"temperature": 0, "num_predict": 150}})
        cmd = json.loads(r.json().get("response", "{}"))
    except Exception as e:
        log.info("llm edit parse failed: %s", e)
        return None
    act = cmd.get("action")
    tgt = str(cmd.get("target") or "").strip()
    if not tgt or tgt.lower() not in text.lower():         # the identifier must literally appear in the user's words
        return None
    if act == "move" and (cmd.get("lat") is not None or cmd.get("lon") is not None):
        for v in (cmd.get("lat"), cmd.get("lon")):
            if v is not None and str(v) not in text and str(float(v)) not in text:
                return None                                   # numbers must come from the user, not the model
        aid, label = _asset_for(cmd.get("kind") or "pole", tgt, out)
        if not aid:
            return label
        a = edits.asset_row(aid)
        p = edits.plan_move(aid, cmd.get("lat") if cmd.get("lat") is not None else a["lat"], cmd.get("lon") if cmd.get("lon") is not None else a["lon"],
                            request_text=text, source="chat", user=user)
    elif act == "set" and cmd.get("field") and cmd.get("value") is not None and str(cmd["value"]).lower() in text.lower():
        if (cmd.get("kind") or "pole") == "dtc":
            d, err = _pick_dtc(tgt, out)
            if not d:
                return err
            p = edits.plan_set_attribute("dtc", d["id"], {cmd["field"]: cmd["value"]}, request_text=text, source="chat", user=user)
        else:
            pole, err = _pick_pole(tgt, out)
            if not pole:
                return err
            p = edits.plan_set_attribute("pole", pole["asset_id"], {cmd["field"]: cmd["value"]}, request_text=text, source="chat", user=user)
    else:
        return None
    return _preview(out, session, p, user) + "\n_(Request interpreted by the local model — check the preview carefully.)_"


# ------------------------------------------------------------------------------------------------ undo / redo / history
def _undo_redo(text, session, user, out):
    m = re.fullmatch(r"\s*(force\s+)?(undo|revert|roll ?back|redo|re-?apply)\s*(?:my\s+|the\s+)?(?:last|latest|previous|recent)?\s*"
                     r"((?:pole\s+)?(?:coordinates?|location|position|gps)\s+)?(?:change|edit|modification|update|transaction|operation|txn)?\s*(?:id\s*)?#?([0-9a-f]{8}[0-9a-f-]{0,28})?\s*[.!]?\s*", text, re.I)
    if not m:
        return None
    force, verb, moved, ref = bool(m.group(1)), m.group(2).lower(), m.group(3), m.group(4)
    redo = verb.startswith("re") and not verb.startswith("rev")
    if not user.get("authenticated"):
        return "Undo and redo need you to be signed in as an Editor or Administrator (top right)."
    if moved and not ref and not redo:     # "coordinate update" must never undo some other kind of change
        last = next((t for t in edits.history(actor=user["username"], limit=20) if t["state"] == "applied"), None)
        if last is None:
            return "You have no change to undo."
        if not any({"latitude", "longitude"} & set(i["new_values"] or {}) for i in last["items"]):
            return (f"Your last change is not a coordinate update: **{last['summary']}** (change `{str(last['txn_id'])[:8]}`). "
                    "Nothing was undone. Say **undo** to reverse it anyway.")
    try:
        r = (edits.redo if redo else edits.undo)(ref or "last", user, force=force)
    except HTTPException as e:
        return f"{'Redo' if redo else 'Undo'} not done: {_http_msg(e)}"
    if r.get("map") and r["map"].get("asset_id"):
        a = graph.get().nodes.get(r["map"]["asset_id"])
        if a and a.get("substation_id"):
            out["map"] = {"substation_id": a["substation_id"], "focus_asset_id": r["map"]["asset_id"], "name": "restored position", "compare": r["map"]}
    out["refresh"] = True
    out["change"] = {"txn_id": r["txn_id"], "state": r["state"]}
    return (f"{'↪️ Redone' if redo else '↩️ Undone'}: **{r['summary']}** (change `{r['txn_id'][:8]}`, {r['rows']} row(s) restored"
            + (", **forced over later edits**" if r["forced"] else "") + f").\nSay **{'undo' if redo else 'redo'}** to reverse this.")


def _history(text, session, user, out):
    if not re.search(r"\b(history|audit|change ?log|changes|modifications|edits)\b", text, re.I):
        return None
    if not re.search(r"\b(show|list|view|display|what|my|history|audit|log|recent|last)\b", text, re.I):
        return None
    if re.search(r"\b(compare|previous version)\b", text, re.I):
        return None
    m = re.search(r"\b(?:for|of|on)\s+(?:the\s+)?(?:pole|dtc|asset)?\s*(?:asset\s*)?" + IDENT + r"\s*$", text, re.I)
    asset_id = nin = None
    if m and not re.fullmatch(r"(me|my|today|all|everything|changes)", m.group(1), re.I):
        ident = m.group(1).rstrip(".")
        poles = edits.find_poles(ident)
        if len(poles) == 1:
            asset_id = poles[0]["asset_id"]
        elif re.fullmatch(r"\d+", ident):
            asset_id = int(ident)
        else:
            nin = ident
    actor = user["username"] if re.search(r"\b(my|mine|i made)\b", text, re.I) and user.get("authenticated") else None
    try:
        h = edits.history(asset_id=asset_id, nin=nin, actor=actor, limit=50)
    except writedb.EditingUnavailable as e:
        return str(e)
    if not h:
        return "No recorded modifications" + (f" for **{nin or asset_id}**." if (nin or asset_id) else ".")
    rows = []
    for t in h:
        ev = " → ".join(f"{e['event']} by {e['actor']} {str(e['at'])[:16]}" for e in t["events"])
        for it in t["items"][:20]:
            for c in it["new_values"]:
                rows.append([str(t["txn_id"])[:8], str(t["created_at"])[:16], t["actor"], t["state"], it["label"] or f"{it['table_name']} #{it['row_pk']}",
                             c, _fmt(it["old_values"].get(c)), _fmt(it["new_values"].get(c)), ev])
    out["table"] = _tbl(["change", "time", "user", "state", "asset", "field", "before", "after", "events"], rows[:500], len(rows) > 500)
    out["history"] = {"asset_id": asset_id, "nin": nin}
    return (f"**{len(h)} change(s)**" + (f" touching **{nin or 'asset ' + str(asset_id)}**" if (nin or asset_id) else "") + ", newest first:\n" +
            "\n".join(f"• `{str(t['txn_id'])[:8]}` {str(t['created_at'])[:16]} — {t['summary']} — by {t['actor']} — **{t['state']}**" for t in h[:15]) +
            "\nUndo a specific one with *undo change &lt;id&gt;*.")


# ------------------------------------------------------------------------------------------------ analysis commands
BACKREF = re.compile(r"\b(?:this|that|the same|same|current|selected|its?)\s+(feeder|dtc|transformer|sub[- ]?station)\b", re.I)


def _scope(txt, session):
    """(kind, id, name) for the scope named in txt. The conversation context is used only for an explicit back-reference
    ("this feeder"); otherwise an unnamed scope means the whole network."""
    from .assistant import find_scope
    t = (txt or "").lower()
    ref = BACKREF.search(t)
    if ref:
        k = {"feeder": "feeder", "dtc": "dtc", "transformer": "dtc"}.get(ref.group(1), "substation")
        c = session["ctx"].get(k)
        if c:
            return k, c["id"], f"{k} {c['name']}"
    if re.search(r"\b(all|entire|whole|every|overall|network-?wide|database)\b", t) and not re.search(r"\b(in|of|under)\s+(?!all\b)\w", t):
        return "all", None, "the whole network"
    kind, ents, amb = find_scope(t, {})
    if kind and ents:
        e = ents[0]
        session["ctx"][kind] = {"id": e["id"], "name": e["name"]}
        return kind, e["id"], f"{kind} {e['name']}"
    return "all", None, "the whole network"


def _map_req(kind, sid, name, analysis):
    if kind == "all" or not sid:
        return None
    if kind == "substation":
        sub, f, d = sid, None, None
    elif kind == "feeder":
        sub, f, d = db.scalar("SELECT sub_station_id FROM feeders WHERE id = :i", {"i": sid}), sid, None
    else:
        sub, f, d = db.scalar("SELECT sub_station_id FROM distribution_transformer_master WHERE id = :i", {"i": sid}), None, sid
    return {"substation_id": sub, "feeder_id": f, "dtc_id": d, "name": name, "analysis": {**analysis, "kind": kind, "id": sid}}


def _rows(items, cols):
    return [[it.get(c) if not isinstance(it.get(c), (list, dict)) else json.dumps(it.get(c)) for c in cols] for it in items]


def _connectivity(text, session, user, out):
    t = text.lower()
    want = None
    if re.search(r"\bcut ?points?\b|\barticulation\b|single points? of failure|critical (poles?|points?)|branch(ing)? poles?", t):
        want = "cut_points"
    elif re.search(r"\bbridges?\b|critical (spans?|connections?|links?)", t):
        want = "bridges"
    elif re.search(r"\b(end ?points?|end poles?|terminal poles?|tail[- ]?end|last poles?)\b", t):
        want = "endpoints"
    elif re.search(r"\bjunctions?\b|branch(ing)? points?|tee[- ]?off", t):
        want = "junctions"
    elif re.search(r"\b(isolated sections?|network breaks?|breaks? in the network|disconnected (sections?|components?|parts?|networks?)|components?|islands?)\b", t):
        want = "network_breaks"
    elif re.search(r"\bduplicate (connections?|links?|records?)\b", t):
        want = "duplicates"
    elif re.search(r"\b(multiple|two|more than one|different|other|cross)[- ]?feeders?\b", t) and re.search(r"\b(poles?|connect)", t):
        want = "cross_feeder"
    elif (q := re.search(r"\b(?:missing|no|without|zero|0)\s+(incoming|outgoing|in|out)\b|\b(incoming|outgoing) connections? (?:is |are )?missing", t)) and "dtc" not in t:
        want = "no_incoming" if (q.group(1) or q.group(2)) in ("incoming", "in") else "no_outgoing"
    elif re.search(r"\b(reversed?|wrong|opposite) (direction|flow)", t):
        want = "reversed"
    elif re.search(r"\b(disconnected|isolated|orphan|unconnected|not connected)\b", t) and re.search(r"\b(ht|lt)\b", t) or \
            re.search(r"\b(find|show|list)\s+(all\s+)?(disconnected|isolated|unconnected)\s+(ht\s+|lt\s+)?poles\b", t) and not re.search(r"\b(in|of|under)\b", t):
        want = "isolated"
    if not want:
        return None
    m = re.search(r"\b(?:in|of|for|under|on|across)\s+(.+)$", text, re.I)
    kind, sid, name = _scope(m.group(1) if m else text, session)
    a = graph.analyze(kind, sid or 0)
    s = a["summary"]
    kf = "HT" if re.search(r"\bht\b", t) else "LT" if re.search(r"\blt\b", t) else None
    head = f"**Connectivity of {name}** (recorded connections only): {s['assets']:,} assets, {s['connections']:,} connections, {s['components']} connected section(s)."
    out["map"] = _map_req(kind, sid, name, {"type": "connectivity", "show": want, "pole_kind": kf})
    if want == "cut_points":
        items = a["cut_points"]
        crit = [c for c in items if c["affected"] >= graph.CRITICAL]
        out["table"] = _tbl(["asset id", "cut point", "outgoing connections", "assets downstream", "of which"], [[c["asset_id"], c["label"], c["outgoing"], c["affected"],
                            ", ".join(f"{v} {k}" for k, v in (c.get("affected_types") or {}).items())] for c in items[:200]], len(items) > 200)
        return (head + f"\n**{s['cut_points']:,} cut points**: poles with 2 or more recorded outgoing connections, where the line splits. "
                f"**{s['critical_cut_points']:,}** of them feed {graph.CRITICAL} or more assets downstream. "
                + (f"Largest: **{items[0]['label']}** — {items[0]['outgoing']} outgoing, {items[0]['affected']:,} assets downstream." if items else ""))
    if want == "bridges":
        out["table"] = _tbl(["from", "to", "assets cut off", "connection ids"], [[b["from_label"], b["to_label"], b["affected"], ", ".join(map(str, b["connection_ids"]))] for b in a["bridges"][:200]])
        return head + f"\n**{s['bridges']:,} bridge connections** — each is the only recorded path to the assets beyond it."
    if want == "endpoints":
        items = [e for e in a["endpoints"] if not kf or e["kind"] in (kf, "HT+LT")]
        out["table"] = _tbl(["asset id", "endpoint", "kind", "lat", "lon"], [[e["asset_id"], e["label"], e["kind"] or e["type"], e["lat"], e["lon"]] for e in items])
        return head + f"\n**{len(items):,} endpoint{' ' + kf if kf else ''} assets** (exactly one recorded connection — the tail ends of lines)."
    if want == "junctions":
        out["table"] = _tbl(["asset id", "junction", "connections"], [[e["asset_id"], e["label"], e["degree"]] for e in a["junctions"]])
        return head + f"\n**{s['junctions']:,} junctions** (three or more recorded connections: branch / tee-off points)."
    if want == "network_breaks":
        comps = a["components"]
        out["table"] = _tbl(["section", "assets", "has a recorded source", "analysed from", "contents"],
                            [[c["index"] + 1, c["size"], "yes" if c["has_source"] else "NO", c["root"]["label"], ", ".join(f"{v} {k}" for k, v in c["types"].items())] for c in comps])
        nos = [c for c in comps if not c["has_source"]]
        return (head + f"\n**{len(comps)} connected section(s)**; **{len(nos)}** have no recorded source equipment (network breaks — they are not "
                f"connected to the substation in the records). Plus **{s['isolated_assets']:,}** poles/DTCs with no connection at all.")
    if want == "duplicates":
        out["table"] = _tbl(["asset A", "asset B", "records", "connection ids"], [[d["a_label"], d["b_label"], d["records"], ", ".join(map(str, d["connection_ids"]))] for d in a["duplicates"]])
        return head + f"\n**{s['duplicate_connections']}** asset pairs are connected by more than one live record. Say *remove duplicate connections in …* to clean them (with preview and undo)."
    if want == "cross_feeder":
        items = a["cross_feeder"]
        multi = sum(1 for c in items if c["multiple"])
        out["table"] = _tbl(["asset id", "pole", "own feeder", "also wired to feeder(s)", "via"], [[c["asset_id"], c["label"], c["own_feeder_name"], ", ".join(x or "?" for x in c["other_feeder_names"]), "; ".join(c["via"])] for c in items])
        return head + (f"\n**{len(items)}** poles are wired (recorded connections) to poles/DTCs of a feeder other than their own, so they connect "
                       f"**two or more feeders**; **{multi}** of them touch two or more *other* feeders. These are either real tie points or mapping errors.")
    if want in ("no_incoming", "no_outgoing"):
        inc = want == "no_incoming"
        allx = a[want]
        items = [e for e in allx if not kf or e["kind"] in (kf, "HT+LT")]
        other = "outgoing" if inc else "incoming"
        out["table"] = _tbl(["asset id", "asset", "kind", f"{other} connections", "lat", "lon"],
                            [[e["asset_id"], e["label"], e["kind"] or e["type"], e[other], e["lat"], e["lon"]] for e in items])
        if kf:
            only = sum(1 for e in items if e["kind"] == kf)
            what = f"**{len(items):,} {kf} pole{'' if len(items) == 1 else 's'}** ({only:,} {kf} + {len(items) - only:,} HT+LT)"
        else:
            what = f"**{len(items):,} {'asset' if inc else 'pole'}{'' if len(items) == 1 else 's'}**"
        dead = sum(1 for e in items if not e[other])
        return (head + f"\n{what} {'has' if len(items) == 1 else 'have'} **no {'incoming' if inc else 'outgoing'} connection** in the recorded direction (from → to)."
                + (f" {dead:,} of them have no {other} connection either (no connection at all inside {name})." if dead else "")
                + ("" if inc else " Poles with no outgoing connection are normally the line ends; the rest may have their connections recorded in the wrong direction."))
    if want == "reversed":
        out["table"] = _tbl(["connection id", "recorded from", "recorded to"], [[r["connection_id"], r["from_label"], r["to_label"]] for r in a["reversed"]])
        return head + f"\n**{s['reversed_direction']}** connections are recorded pointing towards the source (from downstream to upstream)."
    items = [e for e in a["isolated"] if not kf or e["kind"] in (kf, "HT+LT")]
    out["table"] = _tbl(["asset id", "asset", "kind", "lat", "lon"], [[e["asset_id"], e["label"], e["kind"] or e["type"], e["lat"], e["lon"]] for e in items])
    return head + f"\n**{len(items):,} disconnected {kf + ' ' if kf else ''}poles/DTCs** (no connections within the selected network)."


def _dtc_outgoing(text, session, user, out):
    t = text.lower()
    if not re.search(r"\boutgoing\b|\blt (lines?|circuits?) (from|of)\b|\bcircuits? (from|of) dtc", t):
        return None
    if re.search(r"\b(all|every|each) dtcs?\b|\bdtc-?wise\b|\bdtcs and their\b", t):
        m = re.search(r"\b(?:in|of|under|for)\s+(.+)$", text, re.I)
        kind, sid, name = _scope(m.group(1) if m else "", session)
        where = {"substation": "m.sub_station_id = :i", "feeder": "m.feeder_id = :i"}.get(kind, "TRUE")
        dtcs = db.records(f"SELECT m.id FROM distribution_transformer_master m WHERE m.is_delete = 0 AND {where} ORDER BY m.dtc_name", {"i": sid}, limit=5000)
        rows = []
        for d in dtcs:
            o = graph.dtc_outgoing(d["id"])
            rows.append([o["dtc"]["name"], o["dtc"]["code"], o["dtc"]["feeder"], o.get("outgoing_count") if o["transformer_asset_id"] else None,
                         sum(c["poles"] for c in o["circuits"]), sum(c["end_count"] for c in o["circuits"]),
                         round(sum(c["length_m"] for c in o["circuits"])), o["dtc"]["number_of_lt_circuits"], len(o["ht_feed"])])
        out["table"] = _tbl(["DTC", "code", "feeder", "outgoing LT lines (recorded)", "LT poles on them", "end poles", "line length m", "LT circuits (attribute)", "HT feed links"], rows)
        with_rec = sum(1 for r in rows if r[3])
        return (f"**DTC-wise outgoing LT lines for {name}**: {len(rows)} DTCs, {with_rec} with at least one recorded outgoing LT line. "
                "An outgoing line = a recorded connection from the transformer to an LT-side asset; poles and length are counted along the recorded wiring.")
    m = re.search(r"\b(?:dtc|transformer)\s+(?:no\.?|id|code|#)?\s*([\w/#.-]+(?:\s+[A-Za-z][\w.-]*){0,3}?)(?=\s+(?:have|has|got|dtc)\b|\s*\?|\s*$)", text, re.I)
    ident = m.group(1).strip() if m else None
    if not ident and session["ctx"].get("dtc"):
        ident = f"#{session['ctx']['dtc']['id']}"
    if not ident:
        return None
    d, err = _pick_dtc(ident, out)
    if not d:
        return err
    session["ctx"]["dtc"] = {"id": d["id"], "name": d["name"]}
    o = graph.dtc_outgoing(d["id"])
    if not o["transformer_asset_id"]:
        return f"DTC **{d['name']}** ({d['code']}) has no transformer asset, so no outgoing connection can be recorded on it."
    out["table"] = _tbl(["#", "first asset", "recorded direction", "assets", "poles", "end poles", "length m"],
                        [[i + 1, c["first"]["label"], c["recorded_direction"], c["assets"], c["poles"], c["end_count"], c["length_m"]] for i, c in enumerate(o["circuits"])])
    out["map"] = _map_req("dtc", d["id"], f"DTC {d['name']}", {"type": "connectivity", "show": "endpoints"})
    attr = o["dtc"]["number_of_lt_circuits"]
    return (f"DTC **{d['name']}** ({d['code']}, feeder {d['feeder']}) has **{o['outgoing_count']} outgoing LT line(s)** in the recorded connections"
            + (f" (the DTC record says {attr} LT circuit(s))" if attr is not None else "") + ".\n"
            + "\n".join(f"• Line {i + 1}: starts at {c['first']['label']} — {c['poles']} poles, {c['end_count']} end pole(s), ≈{c['length_m']:,.0f} m" for i, c in enumerate(o["circuits"]))
            + (f"\nFed from HT side: {', '.join(x['label'] for x in o['ht_feed'])}." if o["ht_feed"] else "\nNo HT feed connection is recorded on this DTC."))


def _trace(text, session, user, out):
    t = text.lower()
    if not re.search(r"\b(path|trace|upstream|downstream|affected|fails?|failure|outage) \b|connectivity path|from (the )?substation to", t + " "):
        return None
    kind, ident = _target(text)
    if not kind:
        return None
    aid, label = _asset_for(kind, ident, out)
    if not aid:
        return label
    r = graph.trace(aid)
    if not r:
        return f"{label} is not part of the recorded network."
    a = r["asset"]
    sub = a.get("feeder_id")
    n = graph.get().nodes[aid]
    if n.get("substation_id"):
        out["map"] = {"substation_id": n["substation_id"], "focus_asset_id": aid, "name": label, "analysis": {"type": "trace", "asset_id": aid}}
    out["table"] = _tbl(["step", "asset", "type", "NIN"], [[i, p["label"], p["kind"] or p["type"], p["nin"]] for i, p in enumerate(r["path"])])
    d = r["downstream"]
    txt = (f"**{label}** — {len(r['neighbours'])} recorded connection(s)." +
           (f"\nPath from **{r['source']['label']}** (substation side) in **{r['hops']} hops**: " + " → ".join(p["label"] for p in r["path"][:12]) +
            (" → …" if len(r["path"]) > 12 else "") if r["source"] else f"\n{r['note']}"))
    if d.get("count") is not None:
        txt += (f"\nIf it fails, **{d['count']:,} assets** lose their recorded path to the source" +
                (f" ({', '.join(f'{v} {k}' for k, v in d['types'].items())})" if d["count"] else "") + ".")
    return txt


def _validate(text, session, user, out):
    t = text.lower()
    ATTR = (r"nin|pole[ _]?(?:type|height|category|condition|structure|support|number)|voltage(?: level)?|installation date|"
            r"earth(?:ing)?|cross[ -]?arm(?: type)?|insulator(?: type)?|number of stays|stays|gps|coordinates|latitude|longitude")
    spec = re.search(rf"\b(?:no|without|missing|null|blank|empty|lack\w*)\s+({ATTR})\b|\b({ATTR})\s+(?:is |are |was )?(?:missing|null|blank|empty|not (?:recorded|filled|available))\b", t)
    if not spec and not re.search(r"\b(missing attributes?|validat\w*|data quality|quality score|check (the )?(data|attributes|assets)|incorrect|invalid|data issues|"
                     r"duplicate nins?|missing nins?|missing (gps|coordinates|lat)|invalid gps|health report|network health|attribute check)\b", t):
        return None
    if re.search(r"\b(score|quality)\b", t) and re.search(r"\b(each|every|all|substation-?wise|per)\b.*\bsubstations?\b|\bsubstations? scores?\b", t):
        s = validation.substation_scores()
        out["table"] = _tbl(["substation", "code", "quality score", "poles", "DTCs", "main issues"], [[x["name"], x["code"], x["score"], x["poles"], x["dtcs"], "; ".join(x["top_issues"])] for x in s])
        return "**Data-quality score per substation** (100 = every check passes):\n" + "\n".join(f"• {x['name']}: **{x['score'] if x['score'] is not None else 'no poles'}**" for x in s)
    m = re.search(r"\b(?:in|of|for|under|on)\s+(.+)$", text, re.I)
    kind, sid, name = _scope(m.group(1) if m else text, session)
    if re.search(r"\bhealth\b", t) and kind == "feeder":
        h = validation.feeder_health(sid)
        c = h["connectivity"]
        out["map"] = _map_req(kind, sid, name, {"type": "connectivity", "show": "cut_points"})
        v = h["validation"]
        out["table"] = _tbl(["check", "count"], [[x["label"], x.get("count")] for x in v["pole_checks"] + v["dtc_checks"] if x.get("count")])
        return (f"**Network health of {name}** — data-quality score **{h['score']}**/100\n"
                f"Connectivity: {c['assets']:,} assets, {c['components']} section(s), {c['isolated_assets']} disconnected, {c['critical_cut_points']} critical cut points, "
                f"{c['duplicate_connections']} duplicate connections, {c['cross_feeder_links']} cross-feeder links.")
    v = validation.validate(kind, sid, sample=100)
    if spec:                                         # "poles with no NIN" / "pole type missing": the exact count for that attribute
        what = (spec.group(1) or spec.group(2)).strip()
        key = {"nin": "missing_nin", "gps": "missing_coordinates", "coordinates": "missing_coordinates",
               "latitude": "missing_coordinates", "longitude": "missing_coordinates"}.get(what)
        if key:
            c = next((x for x in v["pole_checks"] if x["key"] == key), None)
            cnt, rows_ = (c or {}).get("count", 0), (c or {}).get("assets", [])
            out["table"] = _tbl(["asset id", "NIN", "kind", "lat", "lon"], [[x.get("asset_id"), x.get("nin"), x.get("kind"), x.get("lat"), x.get("lon")] for x in rows_], cnt > len(rows_))
            out["map"] = _map_req(kind, sid, name, {"type": "validation"})
            return f"**{cnt:,} poles** in {name} have {'no NIN' if key == 'missing_nin' else 'missing coordinates'} (of {v['poles']:,} live poles)." + (f" Showing {len(rows_)}." if cnt > len(rows_) else "")
        col = re.sub(r"[ -]+", "_", what)
        col = {"voltage": "voltage_level", "earth": "earth", "earthing": "earth", "stays": "number_of_stays", "crossarm": "cross_arm_type",
               "cross_arm": "cross_arm_type", "cross_arm_type": "cross_arm_type", "insulator": "insulator_type", "pole_number": "pole_number"}.get(col, col)
        m_ = next((x for x in v["missing_attributes"] if x["attribute"] == col), None)
        if m_:
            out["table"] = _tbl(["attribute", "poles missing it", "% of poles"], [[m_["attribute"], m_["missing"], m_["share"]]])
            return f"**{m_['missing']:,} poles** in {name} have no **{col.replace('_', ' ')}** recorded ({m_['share']}% of {v['poles']:,} live poles)."
        return f"This database has no recorded **{what}** attribute that I can check, so I won't guess. Checked attributes: " + ", ".join(x["attribute"] for x in v["missing_attributes"]) + "."
    found = [c for c in v["pole_checks"] + v["dtc_checks"] if c.get("count")]
    rows = []
    for c in found:
        for x in (c.get("assets") or c.get("dtcs") or [])[:100]:
            rows.append([c["label"], x.get("asset_id") or x.get("dtc_id"), x.get("nin") or x.get("name"), x.get("detail")])
    only_missing = re.search(r"missing attributes?", t)
    if only_missing:
        out["table"] = _tbl(["attribute", "poles missing it", "% of poles"], [[m_["attribute"], m_["missing"], m_["share"]] for m_ in v["missing_attributes"]])
    else:
        out["table"] = _tbl(["issue", "asset / DTC id", "NIN / name", "detail"], rows, len(rows) >= 500)
    out["map"] = _map_req(kind, sid, name, {"type": "validation"})
    out["validation"] = {"kind": kind, "id": sid}
    lines = [f"**Attribute validation of {name}** — {v['poles']:,} poles, {v['dtcs']} DTCs — data-quality score **{v['score']}**/100"]
    lines += [f"• {c['label']}: **{c['count']:,}**" for c in sorted(found, key=lambda c: (-c["severity"], -c["count"]))]
    skipped = [c["label"] for c in v["pole_checks"] if c.get("skipped")]
    if skipped:
        lines.append("Skipped (column not in this database): " + ", ".join(skipped))
    if only_missing or re.search(r"\battributes?\b", t):
        lines.append("Missing values: " + ", ".join(f"{m_['attribute']} {m_['missing']:,}" for m_ in v["missing_attributes"] if m_["missing"]) or "none")
    if not found:
        lines.append("No problems found by any check.")
    return "\n".join(lines)


def _gis(text, session, user, out):
    t = text.lower()
    topic = None
    if re.search(r"\btrees?\b|vegetation|encroach", t) and not re.search(r"\bbuilding", t):
        topic = "trees"
    elif re.search(r"\bbuildings?\b|\broads?\b|road crossing|proximity", t):
        topic = "proximity"
    elif re.search(r"\b(span|spans|pole[- ]to[- ]pole distance|dtc[- ]to[- ]pole|distance anomal|overlapp\w*|suspicious (gps|locations?|positions?)|gps (correction|suggestion)s?|wrong (gps|location)s?|outside (the )?(boundar\w+|area))\b", t):
        topic = "anomalies"
    m = re.search(r"\bdistance between\s+(?:the\s+)?(?:pole\s+|dtc\s+)?" + IDENT + r"\s+and\s+(?:the\s+)?(?:pole\s+|dtc\s+)?" + IDENT, text, re.I)
    if m:
        ids = []
        for ident in m.groups():
            p, err = _pick_pole(ident, out)
            if not p:
                return err
            ids.append(p["asset_id"])
        d = gis_analysis.distance(*ids)
        return (f"Straight-line distance: **{d['straight_m']:,} m**" +
                (f"; along the recorded network: **{d['along_network']['length_m']:,} m** ({d['along_network']['hops']} spans)." if d["along_network"] else
                 "; the two assets are not connected through recorded connections."))
    if not topic:
        return None
    m = re.search(r"\b(?:in|of|for|under|on)\s+((?!the configured)(?!ht\b)(?!lt\b).+?)(?:\s+within\b.*)?$", text, re.I)
    kind, sid, name = _scope(m.group(1) if m else text, session)
    if topic == "trees":
        nums = re.search(r"within\s+(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)", t)
        ht = lt = float(nums.group(1)) if nums else None
        e = gis_analysis.encroachment(kind, sid, ht_m=ht, lt_m=lt)
        out["map"] = _map_req(kind, sid, name, {"type": "gis", "show": "trees"})
        rows = [["database (survey)", "pole flagged tree_encroachment", p["asset_id"], p["nin"], p.get("nearby_tree_height"), None] for p in e["survey_flagged_poles"]["poles"]]
        rows += [["GIS (potential)", f"{x['class']} span through {x['area'] or 'wooded/green area'}", x["connection_id"], f"{x['from']} → {x['to']}", None, x["length_inside_m"]]
                 for x in e["spans_through_vegetation"]["items"]]
        rows += [["GIS (potential)", f"tree {x['clearance_m']} m from {x['class']} line", x["connection_id"], f"{x['from']} → {x['to']}", x["height_m"], x["clearance_m"]]
                 for x in e["trees_near_lines"]["items"]]
        out["table"] = _tbl(["basis", "finding", "asset / connection id", "NIN / span", "tree height m", "metres"], rows)
        th = e["thresholds"]
        return ("Choose **Draw geofence** in the GIS tree overlay, click the corners, then select **Finish**.\n"
                f"**Tree encroachment — {name}** (safety distance HT {th['ht_m']} m, LT {th['lt_m']} m)\n"
                f"• **Database finding:** {e['survey_flagged_poles']['count']} poles recorded with tree encroachment by the field survey.\n"
                f"• **GIS potential risk:** {e['spans_through_vegetation']['count']} line spans pass through mapped wooded/green areas (OpenStreetMap)."
                + (f"\n• **GIS potential risk:** {e['trees_near_lines']['count']} trees within the safety distance of a line, {e['trees_near_poles']['count']} near poles."
                   if e["tree_inventory"]["loaded"] else f"\n• {e['tree_inventory']['note']}")
                + "\nGIS findings are potential risks computed from positions and need a field check; database findings are recorded facts.")
    if topic == "proximity":
        p = gis_analysis.proximity(kind, sid)
        out["map"] = _map_req(kind, sid, name, {"type": "gis", "show": "proximity"})
        lines = [f"**Building & road proximity — {name}** (GIS potential risks from OpenStreetMap layers; thresholds: building {p['thresholds']['building_m']} m, road {p['thresholds']['road_m']} m)"]
        rows = []
        if p["lines_near_buildings"].get("count") is not None:
            lines.append(f"• {p['lines_near_buildings']['count']} line spans pass within {p['thresholds']['building_m']} m of a building.")
            rows += [["line near building", x["connection_id"], f"{x['from']} → {x['to']}", x["distance_m"]] for x in p["lines_near_buildings"]["items"]]
        if p["poles_on_road"].get("count") is not None:
            lines.append(f"• {p['poles_on_road']['count']} poles stand within {p['thresholds']['road_m']} m of a road centre line.")
            lines.append(f"• {p['ht_road_crossings']['count']} HT spans cross a road; **{p['ht_road_crossings']['unguarded']}** of them have no guarding recorded on either pole (database).")
            rows += [["HT road crossing" + ("" if x["guarding_recorded"] else " — no guarding recorded"), x["connection_id"], f"{x['from']} → {x['to']} ({x['road']})", None] for x in p["ht_road_crossings"]["items"]]
            rows += [["pole on road", x["asset_id"], f"{x['label']} ({x['road']})", x["distance_m"]] for x in p["poles_on_road"]["items"]]
        if p["lines_near_buildings"].get("count") is None and p["poles_on_road"].get("count") is None:
            lines.append("No building or road layer is imported; run `venv/bin/python -m tools.import_gis_layer basemap` once.")
        out["table"] = _tbl(["finding", "connection / asset id", "where", "metres"], rows)
        return "\n".join(lines)
    a = gis_analysis.anomalies(kind, sid)
    out["map"] = _map_req(kind, sid, name, {"type": "gis", "show": "anomalies"})
    th = a["thresholds"]
    rows = [["long span", x["connection_id"], f"{x['from']} → {x['to']}", x["length_m"], None] for x in a["long_spans"]["items"]]
    rows += [["very short span", x["connection_id"], f"{x['from']} → {x['to']}", x["length_m"], None] for x in a["short_spans"]["items"]]
    rows += [["LT pole far from its DTC", x["asset_id"], x["label"], x["distance_m"], None] for x in a["dtc_far_poles"]["items"]]
    rows += [["suspicious GPS", x["asset_id"], x["label"], None, "; ".join(x["reasons"])] for x in a["suspicious_gps"]["items"]]
    rows += [["GPS correction suggestion", x["asset_id"], x["label"], x.get("moves_m"), x["command"]] for x in a["gps_suggestions"]["items"]]
    rows += [["overlapping poles", x["a"]["asset_id"], f"{x['a']['label']} / {x['b']['label']}", x["distance_m"], None] for x in a["overlapping"]["items"][:100]]
    out["table"] = _tbl(["finding", "id", "asset / span", "metres", "detail / suggested command"], rows)
    return (f"**Position & distance anomalies — {name}** (GIS potential issues, from recorded coordinates)\n"
            f"• Spans longer than {th['span_max_ht_m']:.0f} m (HT) / {th['span_max_lt_m']:.0f} m (LT): **{a['long_spans']['count']}**; shorter than {th['span_min_m']} m: **{a['short_spans']['count']}**\n"
            f"• LT poles more than {th['dtc_pole_max_m']:.0f} m from their DTC: **{a['dtc_far_poles']['count']}**\n"
            f"• Pole pairs closer than {th['overlap_m']} m (overlapping / duplicated): **{a['overlapping']['count']}**\n"
            f"• Suspicious GPS positions: **{a['suspicious_gps']['count']}**\n"
            f"• GPS correction suggestions: **{a['gps_suggestions']['count']}** — each comes with a *move …* command you can send to get a preview.")


def _compare(text, session, user, out):
    if not re.search(r"\b(compare|comparison|diff|what changed|changes since)\b", text, re.I) or not re.search(r"\b(version|network|feeder|previous|earlier|snapshot|before)\b", text, re.I):
        return None
    kind, sid, name = _scope(text, session)
    if kind == "all":
        return "Name the feeder, DTC or substation to compare (e.g. *compare feeder 11KV CHETNA with the previous version*)."
    try:
        r = graph.compare(kind, sid)
    except writedb.EditingUnavailable as e:
        return str(e)
    if r.get("baseline_created"):
        return f"**{name}**: {r['message']}"
    s = r["summary"]
    rows = [["connection added", c["connection_id"], f"{c['from']} → {c['to']}", None] for c in r["connections_added"]]
    rows += [["connection removed", c["connection_id"], f"{c['from']} → {c['to']}", None] for c in r["connections_removed"]]
    rows += [["asset moved", m["asset_id"], f"{m['type']} {m['nin']}", m["distance_m"]] for m in r["assets_moved"]]
    rows += [["asset added", x["asset_id"], x["label"], None] for x in r["assets_added"]] + [["asset removed", x["asset_id"], x["label"], None] for x in r["assets_removed"]]
    out["table"] = _tbl(["change", "id", "what", "moved m"], rows)
    out["map"] = _map_req(kind, sid, name, {"type": "compare"})
    return (f"**{name}: current network vs version of {str(r['snapshot']['created_at'])[:16]}** ({r['snapshot']['reason']})\n"
            f"• Connections: +{s['connections_added']} / −{s['connections_removed']}\n• Assets: +{s['assets_added']} / −{s['assets_removed']}, moved {s['assets_moved']}\n"
            + (("Changes recorded since then: " + "; ".join(f"`{str(c['txn_id'])[:8]}` {c['summary']} ({c['state']})" for c in r["changes_since"][:8])) if r["changes_since"] else
               "No edits were made through this assistant since then (differences come from other systems)." if any(s.values()) else "No differences."))


def _feeder_wise(text, session, user, out):
    t = text.lower()
    if not re.search(r"\bfeeder[- ]?wise\b|\bper feeder\b|\beach feeder\b|\bby feeder\b", t) or not re.search(r"\bht\b|\bpoles?\b", t):
        return None
    kind, sid, name = _scope(text, session)
    g = graph.get()
    where = "f.sub_station_id = :i" if kind == "substation" else "f.id = :i" if kind == "feeder" else "TRUE"
    feeders = db.records(f"""SELECT f.id, f.name, f.code, ss.name AS substation FROM feeders f LEFT JOIN sub_stations ss ON ss.id = f.sub_station_id
                             WHERE f.is_delete = 0 AND {where} ORDER BY ss.name, f.name""", {"i": sid})
    rows = []
    for f in feeders:
        ht = [a for a, n in g.nodes.items() if n["feeder_id"] == f["id"] and n["kind"] in ("HT", "HT+LT") and not n["dtc_id"]]
        conn = sum(1 for a in ht if g.adj.get(a))
        rows.append([f["substation"], f["name"], f["code"], len(ht), conn, len(ht) - conn])
    out["table"] = _tbl(["substation", "feeder", "code", "HT poles", "with a recorded connection", "disconnected"], rows)
    return f"**Feeder-wise HT pole count** ({name}): {sum(r[3] for r in rows):,} HT poles on {len(rows)} feeders (HT and HT+LT poles assigned to the feeder, not to a DTC)."


# ------------------------------------------------------------------------------------------------ entry
def handle(message: str, session: dict, user: dict, out: dict):
    text = (message or "").strip()
    pair = re.fullmatch(r"(?:check |validate )?(?:connect|wire|link) asset #?(\d+) (?:to|→|->) asset #?(\d+)[?.]?", text, re.I)
    if pair:
        error = topology.check_pair(graph.get(fresh=True), int(pair[1]), int(pair[2]), "connection")
        if error:
            return f"Blocked. {error}. Nothing was changed."
        return "No prohibited direct connection found by the wiring checks. No connection was created."
    error = topology.command_error(text)
    if error:
        return f"Blocked. {error}. Nothing was changed."
    # confirmation of a pending preview
    if not session.get("pending") and (YES.match(text) or NO.match(text)) and len(text) < 12:
        return "There is no proposed change waiting for confirmation."
    if session.get("pending") and (YES.match(text) or NO.match(text)):
        pid = session.pop("pending")
        if not edits.get_pending(pid):
            return "That preview has already been handled or expired. Check Changes & Undo for saved edits."
        out["resolved_preview"] = pid
        if NO.match(text):
            edits.cancel(pid)
            return "Cancelled — nothing was changed."
        try:
            r = edits.confirm(pid, user)
        except HTTPException as e:
            if e.status_code in (401, 403):
                out.pop("resolved_preview", None)
                session["pending"] = pid           # keep it: the user can sign in and say yes again
            return f"Not saved: {_http_msg(e)}"
        except writedb.EditingUnavailable as e:
            return str(e)
        out["refresh"] = True
        out["saved_txn"] = r["txn_id"]
        if r.get("map") and r["map"].get("asset_id"):
            a = graph.get().nodes.get(r["map"]["asset_id"])
            if a and a.get("substation_id"):
                out["map"] = {"substation_id": a["substation_id"], "focus_asset_id": r["map"]["asset_id"], "name": "updated", "compare": r["map"] if r["map"].get("after") else None}
        return (f"✅ Saved: **{r['summary']}** — {r['rows']} row(s), change id `{r['txn_id'][:8]}`."
                + (f"\nBackup of the original rows: `{r['backup_file']}`." if r.get("backup_file") else "")
                + "\nSay **undo** to reverse it.")
    try:
        for fn in (_undo_redo, _history, _compare, _remove_conn, _mapping, _bulk, _pole_move, _move, _set_attr):
            r = fn(text, session, user, out)
            if r:
                return r
        for fn in (_dtc_outgoing, _feeder_wise, _trace, _validate, _gis, _connectivity):
            r = fn(text, session, user, out)
            if r:
                return r
        if EDIT_VERB.search(text) and re.search(r"\b(pole|dtc|transformer|asset)\b", text, re.I) and \
                re.search(r"\b(to|as|=)\b", text, re.I) and not re.search(r"\?\s*$", text):
            r = _llm_edit(text, session, user, out)
            if r:
                return r
            return ("I couldn't turn that into a precise change, so nothing was done. Examples:\n"
                    "• *Change pole PL123 latitude to 19.1234 and longitude to 73.1234*\n• *Set pole_condition of pole asset 1234 to Good*\n"
                    "• *Set pole_height to 9 for all LT poles in 11KV CHETNA feeder where pole_height is missing*\n"
                    "• *Map DTC 4396115 to feeder 11KV CHETNA* · *Assign pole asset 1234 to DTC #12*")
    except edits.BadValue as e:
        return f"Not changed: {e}"
    except writedb.EditingUnavailable as e:
        return str(e)
    return None
