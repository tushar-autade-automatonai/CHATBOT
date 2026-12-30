"""Route chat to local reference, calculation, reporting, command and model tools."""
import json
import logging
import re
import uuid
from cachetools import TTLCache

from . import config, db, geo, hierarchy, llm, local_llm, network as net, schema_ctx, spelling, sqlguard, specialists, substation_chat, pole_conditions, asset_reports
from .dq import chat as dq_chat
from .agents import memory as agent_memory, orchestrator

log = logging.getLogger("msedcl.assistant")

SESSIONS: TTLCache = TTLCache(maxsize=2000, ttl=3600)

# ------------------------------------------------------------------ language support
MR_LEXICON = {
    "किती": "how many", "उपकेंद्रे": "substations", "उपकेंद्र": "substation", "उपकेन्द्र": "substation", "सबस्टेशन": "substation",
    "फीडर": "feeder", "वाहिनी": "feeder", "डीटीसी": "dtc", "रोहित्र": "dtc", "ट्रान्सफॉर्मर": "transformer", "ट्रान्सफार्मर": "transformer",
    "खांबे": "poles", "खांब": "pole", "खांबांची": "poles", "पोल": "pole", "आकृती": "diagram", "आराखडा": "diagram", "डायग्राम": "diagram",
    "नकाशा": "map", "मॅप": "map", "नकाशावर": "map", "दाखवा": "show", "दाखव": "show", "सांगा": "show", "यादी": "list", "जोडलेले": "connected", "जोडलेली": "connected",
    "तुटलेले": "disconnected", "तुटलेली": "disconnected", "अनाथ": "orphan", "बेवारस": "orphan", "विभाग": "division", "मंडळ": "circle",
    "संपूर्ण": "complete", "श्रेणी": "hierarchy", "एकूण": "total", "सर्व": "all", "एचटी": "ht", "एलटी": "lt", "हायटेंशन": "ht",
    "लोटेंशन": "lt", "नेटवर्क": "network", "सारांश": "summary", "माहिती": "summary",
}
_DEV = re.compile(r"[ऀ-ॿ]")


def detect_language(text: str) -> str:
    return "mr" if len(_DEV.findall(text)) >= 2 else "en"


def to_english_keywords(text: str) -> str:
    """Append English keywords for known Marathi terms so the rule engine can route Marathi questions."""
    out = text
    for k in sorted(MR_LEXICON, key=len, reverse=True):
        out = out.replace(k, f" {MR_LEXICON[k]} ")
    return out


T = {  # rule-engine answer templates
    "overview": {"en": "**{name}** — {feeders} feeders, {dtcs} DTCs, {poles} poles ({ht} HT, {lt} LT, {both} HT+LT, {unk} unspecified).",
                 "mr": "**{name}** — {feeders} फीडर, {dtcs} डीटीसी, {poles} खांब ({ht} एचटी, {lt} एलटी, {both} एचटी+एलटी, {unk} अनिर्दिष्ट)."},
    "connected": {"en": "{c} poles are connected to the network and {o} are orphans (no incoming or outgoing connections).",
                  "mr": "{c} खांब नेटवर्कशी जोडलेले आहेत आणि {o} खांब जोडणीविना (अनाथ) आहेत."},
    "feeders": {"en": "**{name}** has **{n}** feeders:", "mr": "**{name}** अंतर्गत **{n}** फीडर आहेत:"},
    "dtcs": {"en": "**{n}** DTCs under {scope}:", "mr": "{scope} अंतर्गत **{n}** डीटीसी आहेत:"},
    "dtc_poles": {"en": "DTC **{name}** (code {code}) has **{n}** poles — {ht} HT, {lt} LT, {both} HT+LT, {unk} unspecified.",
                  "mr": "डीटीसी **{name}** (कोड {code}) वर **{n}** खांब आहेत — {ht} एचटी, {lt} एलटी, {both} एचटी+एलटी, {unk} अनिर्दिष्ट."},
    "not_found": {"en": "I couldn't find a {kind} matching \"{q}\" in the database.", "mr": "डेटाबेसमध्ये \"{q}\" शी जुळणारे {kind} सापडले नाही."},
    "ambiguous": {"en": "Several {kind}s match — which one do you mean?", "mr": "अनेक {kind} जुळतात — कोणते अभिप्रेत आहे?"},
    "diagram": {"en": "Here is the interactive network diagram for **{name}**. Expand a DTC to load its poles; red items are orphan / disconnected / missing.",
                "mr": "**{name}** चा परस्परसंवादी नेटवर्क आराखडा खाली आहे. खांब पाहण्यासाठी डीटीसी उघडा; लाल घटक अनाथ / तुटलेले / गहाळ आहेत."},
    "map": {"en": "Map for **{name}**: {located} of {total} poles have coordinates and are plotted (**{ht} HT**, **{lt} LT**, **{both} HT+LT**); {dtcs} DTCs ({dtc_xy} located). {lines} connection lines are drawn from recorded connections only; {orphan} plotted poles have no connection record, so their connection is unknown (not drawn).",
            "mr": "**{name}** चा नकाशा: {total} पैकी {located} खांबांचे निर्देशांक उपलब्ध असून ते दाखवले आहेत (**{ht} एचटी**, **{lt} एलटी**, **{both} एचटी+एलटी**); {dtcs} डीटीसी ({dtc_xy} स्थान उपलब्ध). {lines} जोडणी रेषा फक्त नोंदवलेल्या जोडण्यांवरून काढल्या आहेत; {orphan} खांबांची जोडणी नोंद नाही म्हणून ती अज्ञात आहे (रेषा नाही)."},
    "issues": {"en": "Connection check for **{name}**:", "mr": "**{name}** साठी जोडणी तपासणी:"},
    "need_entity": {"en": "I couldn't match a substation, feeder or DTC from your message. Please give a name or code that exists in the database (e.g. \"33KV PANNALALNAGAR\").",
                    "mr": "कोणते उपकेंद्र, फीडर किंवा डीटीसी? कृपया नाव किंवा कोड द्या (उदा. \"33KV PANNALALNAGAR\")."},
}


def t(key, lang, **kw):
    return T[key][lang if lang in T[key] else "en"].format(**kw)


def n_(x):
    return f"{int(x):,}"


# ---------------------------------------------------------------------------- session
def get_session(sid: str | None):
    sid = sid or uuid.uuid4().hex
    if sid not in SESSIONS:
        SESSIONS[sid] = {"ctx": {}, "history": [], "last_sql": []}
    return sid, SESSIONS[sid]


# -------------------------------------------------------------------- shared tool impls
def run_user_sql(sql: str, max_rows: int | None = None):
    """The ONLY path for free-form SQL: validate -> wrap with LIMIT -> read-only txn with timeout."""
    known = set(schema_ctx.all_tables())
    try:
        clean, tables = sqlguard.validate(sql, known)
    except sqlguard.SQLRejected as e:
        return {"error": f"Query rejected: {e}"}
    try:
        cols, rows, trunc = db.query(sqlguard.with_limit(clean, config.MAX_ROWS + 1), limit=config.MAX_ROWS, internal=False, trace_as=clean)
    except Exception as e:
        msg = str(getattr(e, "orig", e)).split("\n")[0]
        return {"error": f"Database error: {msg}", "sql": clean}
    return {"columns": cols, "rows": rows, "truncated": trunc, "row_count": len(rows), "sql": clean, "tables": tables}


def entity_pick(kind: str, text: str):
    m = net.resolve(kind, text)
    return m


def tool_find_entity(args):
    kind, name = args.get("kind", "substation"), args.get("name", "")
    if kind not in ("substation", "feeder", "dtc"):
        return {"error": "kind must be substation, feeder or dtc"}
    return {"matches": net.resolve(kind, name, limit=6)}


def tool_substation(args):
    sid = int(args["substation_id"])
    s = net.substation_summary(sid)
    return s or {"error": "substation not found"}


def tool_tree(args):
    tree = net.substation_tree(int(args["substation_id"]))
    if not tree:
        return {"error": "substation not found"}
    return {"substation": tree["substation"], "summary": tree["summary"],
            "feeders": [{"id": f["id"], "name": f["name"], "code": f["code"], "dtc_count": f["dtc_count"], "poles": f["poles"],
                         "poles_directly_on_feeder": f["poles_direct"]["total"]} for f in tree["feeders"]],
            "note": "Use list_dtcs for DTCs under a feeder; DTC names are not unique, use ids."}


def tool_dtcs(args):
    tree = net.substation_tree(int(args["substation_id"]))
    if not tree:
        return {"error": "substation not found"}
    fid = args.get("feeder_id")
    out = []
    for f in tree["feeders"]:
        if fid and f["id"] != int(fid):
            continue
        for d in f["dtcs"]:
            out.append({"id": d["id"], "name": d["name"], "code": d["code"], "feeder": f["name"], "poles": d["poles"],
                        "orphan_poles": d["orphan_poles"], "has_transformer_asset": bool(d["asset_id"])})
    return {"count": len(out), "dtcs": out[:int(args.get("limit", 60))]}


def tool_dtc_poles(args):
    d = net.dtc_detail(int(args["dtc_id"]), page=int(args.get("page", 1)), page_size=int(args.get("page_size", 50)), kind=args.get("kind"))
    if not d:
        return {"error": "DTC not found"}
    return {"dtc": d["dtc"], "counts": d["counts"], "page": d["page"], "returned": len(d["poles"]), "total": d["total"],
            "poles": [{k: p[k] for k in ("nin", "pole_no", "kind", "pole_type", "pole_condition", "status", "active_connections")} for p in d["poles"]],
            "has_transformer_asset": bool(d["asset_id"])}


def tool_issues(args):
    r = net.substation_issues(int(args["substation_id"]), limit=int(args.get("limit", 15)))
    return r or {"error": "substation not found"}


def tool_trace(args):
    r = net.dtc_trace(int(args["dtc_id"]))
    if "error" in r:
        return r
    return {"nodes": len(r["nodes"]), "edges": len(r["edges"]), "max_depth": r["max_depth"], "leaf_poles": r["leaf_count"], "truncated": r["truncated"]}


# --------------------------------------------------------------------------- LLM agent
TOOLS = [
    {"name": "find_entity", "description": "Look up a substation, feeder or DTC by (approximate) name or code. ALWAYS call this before using an id. DTC names repeat across feeders - show all matches if several.",
     "input_schema": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["substation", "feeder", "dtc"]}, "name": {"type": "string"}}, "required": ["kind", "name"]}},
    {"name": "substation_overview", "description": "Counts for one substation: feeders, DTCs, HT/LT poles, connected vs orphan poles.",
     "input_schema": {"type": "object", "properties": {"substation_id": {"type": "integer"}}, "required": ["substation_id"]}},
    {"name": "substation_hierarchy", "description": "Complete hierarchy of a substation: feeders with DTC counts and pole counts, plus org path (region/zone/circle/division/sub-division/BU).",
     "input_schema": {"type": "object", "properties": {"substation_id": {"type": "integer"}}, "required": ["substation_id"]}},
    {"name": "list_dtcs", "description": "DTCs under a substation (optionally one feeder) with HT/LT pole counts.",
     "input_schema": {"type": "object", "properties": {"substation_id": {"type": "integer"}, "feeder_id": {"type": "integer"}, "limit": {"type": "integer"}}, "required": ["substation_id"]}},
    {"name": "dtc_poles", "description": "Poles assigned to a DTC (HT/LT counts + paginated list with NIN, pole number, connection status).",
     "input_schema": {"type": "object", "properties": {"dtc_id": {"type": "integer"}, "kind": {"type": "string", "enum": ["HT", "LT", "HT+LT"]}, "page": {"type": "integer"}, "page_size": {"type": "integer"}}, "required": ["dtc_id"]}},
    {"name": "network_issues", "description": "Orphan poles, poles not linked to a feeder/DTC, DTCs without poles / transformer asset, feeders without DTCs, deleted connections - for one substation.",
     "input_schema": {"type": "object", "properties": {"substation_id": {"type": "integer"}, "limit": {"type": "integer"}}, "required": ["substation_id"]}},
    {"name": "trace_dtc_network", "description": "Walk the physical connections outward from a DTC's transformer to the last connected poles (bounded). Returns node/edge counts and depth.",
     "input_schema": {"type": "object", "properties": {"dtc_id": {"type": "integer"}}, "required": ["dtc_id"]}},
    {"name": "show_diagram", "description": "Display the interactive network diagram (substation -> feeders -> DTCs -> HT/LT poles) to the user. Call this whenever the user asks for a diagram, graph, map of connections or complete network.",
     "input_schema": {"type": "object", "properties": {"substation_id": {"type": "integer"}, "focus_dtc_id": {"type": "integer"}}, "required": ["substation_id"]}},
    {"name": "show_map", "description": "Display the interactive geographic map (real latitude/longitude from the database, lines only from recorded connections) for a substation, feeder or DTC. Call this when the user asks for a map, locations, or to see assets on the map. Pass the most specific id known.",
     "input_schema": {"type": "object", "properties": {"substation_id": {"type": "integer"}, "feeder_id": {"type": "integer"}, "dtc_id": {"type": "integer"}}}},
    {"name": "run_sql", "description": "Run ONE read-only PostgreSQL SELECT for questions the other tools can't answer (counts, joins, group-bys). Only SELECT/WITH; sensitive tables are blocked; rows are capped. Inspect columns with describe_table when unsure - never guess column names.",
     "input_schema": {"type": "object", "properties": {"sql": {"type": "string"}, "purpose": {"type": "string"}}, "required": ["sql"]}},
    {"name": "describe_table", "description": "List the actual columns and types of a table.",
     "input_schema": {"type": "object", "properties": {"table": {"type": "string"}}, "required": ["table"]}},
]

SYSTEM_RULES = """You are the MSEDCL Electrical Network Data Assistant. You answer questions about the MSEDCL distribution network using ONLY data returned by your tools from the live PostgreSQL database.

Rules:
- Never state a count, name, code or connection you did not get from a tool result in this conversation. If a tool returns nothing or an error, say so plainly and explain why (e.g. the data is not recorded, or the name was not found). Never invent or estimate.
- Resolve names with find_entity before using ids. If several matches are close, ask the user which one. DTC names repeat; identify them by id and mention the feeder.
- Prefer the dedicated network tools; use run_sql for anything else. Use the schema below; do not guess column names (use describe_table). Always exclude soft-deleted rows as described.
- For "diagram / graph / complete network" requests call show_diagram, then summarise the counts.
- For "map / location / on the map" requests call show_map with the most specific id (dtc_id, else feeder_id, else substation_id) and summarise its stats. Never describe a connection that is not in the data; poles without a connection record are "unknown", not "disconnected by distance".
- Mention caveats from the data (e.g. poles with unspecified HT/LT, poles at soft-deleted sites are excluded, orphan = no incoming or outgoing connections. Avoid the word "live" when describing connections).
- Reply in the user's language (English or Marathi). Keep asset names, codes and NINs exactly as in the data. Be concise; use short bullet lists. Do not paste raw JSON.
- Conversation context: the user may ask follow-ups ("and its feeders?"); use the entities listed under CONTEXT.
"""


def build_system():
    return SYSTEM_RULES + "\n\nDATABASE SCHEMA\n" + schema_ctx.build()


def llm_answer(message: str, session: dict, out: dict):
    """Run the tool-using agent. Raises on infrastructure problems so the caller can fall back to rules."""
    follow = bool(FOLLOW_UP.search(message))
    ctx = session["ctx"] if follow else {}
    hint = ""
    if ctx:
        hint = "\n\nCONTEXT (entities from earlier in this conversation): " + json.dumps(
            {k: v for k, v in ctx.items() if k in ("substation", "feeder", "dtc")}, ensure_ascii=False)
    successful = []

    def dispatch(name, args):
        if name == "find_entity":
            r = tool_find_entity(args)
            if r.get("matches"):
                m = r["matches"][0]
                session["ctx"][args.get("kind", "substation")] = {"id": m["id"], "name": m["name"]}
            return r
        if name == "substation_overview":
            return tool_substation(args)
        if name == "substation_hierarchy":
            return tool_tree(args)
        if name == "list_dtcs":
            return tool_dtcs(args)
        if name == "dtc_poles":
            return tool_dtc_poles(args)
        if name == "network_issues":
            return tool_issues(args)
        if name == "trace_dtc_network":
            return tool_trace(args)
        if name == "show_diagram":
            info = net.substation_info(int(args["substation_id"]))
            if not info:
                return {"error": "substation not found"}
            out["diagram"] = {"substation_id": info["id"], "name": info["name"], "focus_dtc_id": args.get("focus_dtc_id")}
            session["ctx"]["substation"] = {"id": info["id"], "name": info["name"]}
            return {"shown": True, "name": info["name"]}
        if name == "show_map":
            res = _map_payload(args.get("substation_id"), args.get("feeder_id"), args.get("dtc_id"), session)
            if not res:
                return {"error": "map scope not found"}
            out["map"] = res[0]
            return {"shown": True, **res[1]}
        if name == "run_sql":
            r = run_user_sql(args.get("sql", ""))
            if "rows" in r:
                out["table"] = {"columns": r["columns"], "rows": r["rows"], "truncated": r["truncated"]}
                return {"columns": r["columns"], "rows": r["rows"][:60], "row_count": r["row_count"], "truncated": r["truncated"] or r["row_count"] > 60,
                        "tables_used": r["tables"]}
            return r
        if name == "describe_table":
            return {"columns": schema_ctx.describe_table(args.get("table", ""))}
        return {"error": f"unknown tool {name}"}

    def exec_tool(name, args):
        result = dispatch(name, args)
        if "error" not in result and name != "describe_table":
            successful.append(name)
        return result

    msgs = (session["history"][-8:] if follow else []) + [{"role": "user", "content": message + hint}]
    text = llm.run_agent(build_system(), TOOLS, msgs, exec_tool)
    if not successful:
        raise RuntimeError("No successful data tool call")
    out["evidence"] = specialists.evidence("Network AI", "Anthropic with database tools", successful)
    return text


# --------------------------------------------------------------------------- rule engine
def _kinds_in(text: str):
    return {
        "dtc": bool(re.search(r"\b(dtc|dtcs|transformer|transformers)\b", text)),
        "feeder": bool(re.search(r"\bfeeders?\b", text)),
        "substation": bool(re.search(r"\b(sub[- ]?stations?|s/s|ss)\b", text)),
        "pole": bool(re.search(r"\bpoles?\b", text)),
    }


REQ_LEADS = {"show", "list", "all", "the", "of", "many", "count", "give", "me", "find", "total", "number", "which", "each", "every",
             "ht", "lt", "connected", "get", "display", "any", "are", "is", "what", "how", "a", "an", "no", "my", "these", "those", "and"}
NARROW_WORD = {"dtc": r"\b(?:dtc|transformer)\b", "feeder": r"\bfeeder\b", "substation": r"\b(?:sub[- ]?station|s/s)\b"}
# a real back-reference names what it points at ("this feeder", "those poles", "its DTCs"); a bare "that"/"which" is usually
# a relative pronoun ("poles that have no NIN") and must NOT pull in an earlier question's scope
FOLLOW_UP = re.compile(r"\b(this|that|these|those|the same|selected|current|above|previous|said)\s+(sub[- ]?stations?|s/s|feeders?|dtcs?|transformers?|poles?|ones?|network|area|scope|assets?)\b"
                       r"|\b(its|their)\b|^\s*(and|also|what about|how about)\b", re.I)


def find_scope(text: str, ctx: dict):
    """Most specific named entity in the message: dtc > feeder > substation. Falls back to conversation context."""
    found = {}
    order = ["dtc", "feeder", "substation"]
    # "<requested> in/of/under <scope>": the requested kind cannot be the scope, e.g. "feeders in X" -> X is a substation,
    # "dtcs in X" -> X is a feeder or substation
    # ... but only when the noun is the thing asked for ("dtcs in X", "show feeder in X"), not the end of a name ("water works feeder in X")
    req = None                                   # the requested noun: "feeder", "dtc" or "pole" (singular or plural)
    for m in re.finditer(r"(?:^|(\S+)\s+)(feeders|dtcs|poles|feeder|dtc|pole)\s+(?:(?:are|is)\s+(?:there\s+)?|exists?\s+|present\s+|available\s+)?(?:in|of|under|for|from|on|at)\b", text):
        prev = (m.group(1) or "").lower()
        if m.group(2).endswith("s") or not prev or prev in REQ_LEADS:
            req = m.group(2)
            break
    allowed = {"feeder": ["substation"], "dtc": ["feeder", "substation"], "pole": ["dtc", "feeder", "substation"]}[
        "feeder" if req.startswith("feeder") else "dtc" if req.startswith("dtc") else "pole"] if req else None
    tail = re.search(r"\b(dtcs?|transformer|feeders?|sub[- ]?stations?|s/s)\W*$", text)   # "dtc in <name> feeder": the closing noun says what <name> is
    tail_kind = None if not tail else ("dtc" if tail.group(1).startswith(("dtc", "trans")) else "feeder" if tail.group(1).startswith("feeder") else "substation")
    if tail_kind:
        order.remove(tail_kind); order.insert(0, tail_kind)
    elif not req:
        for word, k in ((r"\b(?:dtc|transformer)\b", "dtc"), (r"\bfeeder\b", "feeder"), (r"\bsub[- ]?station\b|\bs/s\b", "substation")):
            if re.search(word, text):
                order.remove(k); order.insert(0, k)
                break
    hinted = bool(tail_kind or req or any(re.search(w, text) for w in (r"\b(?:dtc|transformer|feeder)\b", r"\bsub[- ]?station\b|\bs/s\b")))
    # final ranking: kinds that can be the scope first, then the kind the sentence hints at, then the best name-match score
    best = {k: (net.resolve(k, text) or [{"score": 0}])[0]["score"] for k in order}
    hint_kind = order[0] if hinted and (not allowed or len(allowed) == 3) else None      # "poles in X feeder": the closing noun decides
    order = sorted(order, key=lambda k: (0 if (not allowed or k in allowed) else 1, 0 if k == hint_kind else 1, -best[k]))
    for kind in order:
        m = net.resolve(kind, text)
        if m and m[0]["score"] >= (0.55 if kind == hint_kind else 0.6):
            found[kind] = m
    # "<name> feeder in <name> substation" / "<name> dtc in <name> feeder": the narrower entity named inside the wider one wins
    for narrow, wide, col, tbl in (("dtc", "feeder", "feeder_id", "distribution_transformer_master"),
                                   ("dtc", "substation", "sub_station_id", "distribution_transformer_master"),
                                   ("feeder", "substation", "sub_station_id", "feeders")):
        if (not allowed or narrow in allowed) and narrow in found and wide in found and re.search(NARROW_WORD[narrow] + r".{0,60}\b(in|of|under|from|at)\b.{0,60}" + NARROW_WORD[wide], text):
            parents = {w["id"] for w in found[wide] if w["score"] >= 0.6}      # names overlap ("WATER WORKS" is a feeder and a substation): any good match
            inside = [m for m in found[narrow] if db.scalar(f"SELECT {col} FROM {tbl} WHERE id = :i", {"i": m["id"]}) in parents]
            if inside:
                return narrow, inside[:1] if narrow != "dtc" else inside, narrow == "dtc" and len(inside) > 1
    for kind in order:
        if kind in found:
            ms = found[kind]
            amb = len(ms) > 1 and ms[1]["score"] >= ms[0]["score"] - 0.05 and kind != "dtc"
            if amb and kind == "substation":
                tied = [x for x in ms if x["score"] >= ms[0]["score"] - 0.05]
                live = [x for x in tied if net.substation_has_network(x["id"])]
                if len(live) == 1:          # same-named substations, only one has feeders/DTCs -> that is the one meant (and say so)
                    pick = {**live[0], "also": [x["name"] for x in tied if x["id"] != live[0]["id"]]}
                    return kind, [pick], False
            if kind == "dtc":      # dtc names repeat by design -> keep all equally good matches as candidates
                best = [x for x in ms if x["score"] >= ms[0]["score"] - 0.01]
                return kind, best, len(best) > 1
            return kind, ms[:1] if not amb else ms[:5], amb
    if not FOLLOW_UP.search(text):                        # each question stands on its own unless it refers back ("this feeder", "its poles")
        return None, [], False
    ref = re.search(r"\b(?:this|that|these|those|same|its|their|above|previous|selected|current)\s+(dtc|transformer|feeder|sub[- ]?station)", text)
    pref = [] if not ref else ["dtc" if ref.group(1) in ("dtc", "transformer") else "feeder" if ref.group(1) == "feeder" else "substation"]
    if pref and not ctx.get(pref[0]) and pref[0] != "dtc":        # "this feeder" after a DTC question: the DTC's own feeder / substation
        src = ctx.get("dtc") or (ctx.get("feeder") if pref[0] == "substation" else None)
        if src:
            tbl = "distribution_transformer_master" if ctx.get("dtc") else "feeders"
            col = "feeder_id" if pref[0] == "feeder" else "sub_station_id"
            r = db.records(f"""SELECT x.id, x.name FROM {tbl} t JOIN {"feeders" if pref[0] == "feeder" else "sub_stations"} x ON x.id = t.{col}
                               WHERE t.id = :i""", {"i": src["id"]})
            if r:
                return pref[0], [{"id": r[0]["id"], "name": r[0]["name"], "code": None, "from_ctx": True}], False
    for kind in pref + ["dtc", "feeder", "substation"]:          # follow-up: reuse context, the kind named in "this feeder" first
        if ctx.get(kind):
            return kind, [{"id": ctx[kind]["id"], "name": ctx[kind]["name"], "code": None, "from_ctx": True}], False
    return None, [], False


def _sub_of(kind: str, ent: dict):
    if kind == "substation":
        return ent["id"]
    if kind == "feeder":
        return db.scalar("SELECT sub_station_id FROM feeders WHERE id = :i", {"i": ent["id"]})
    return db.scalar("SELECT sub_station_id FROM distribution_transformer_master WHERE id = :i", {"i": ent["id"]})


def _tbl(cols, rows, trunc=False):
    return {"columns": cols, "rows": rows, "truncated": trunc}


def _map_payload(sub_id, feeder_id, dtc_id, session):
    """(request for the UI, stats) for a map scope; all numbers come from geo.map_data."""
    d = geo.map_data(sub_id, feeder_id, dtc_id)
    if not d:
        return None
    st = d["stats"]
    if d["scope"] == "dtc":
        name = next((x["name"] for x in d["dtcs"]), "DTC")
    elif d["scope"] == "feeder":
        name = d["feeders"][0]["name"] if d["feeders"] else "feeder"
    else:
        name = d["substation"]["name"]
    session["ctx"]["substation"] = {"id": d["substation"]["id"], "name": d["substation"]["name"]}
    req = {"substation_id": d["substation"]["id"], "feeder_id": feeder_id, "dtc_id": dtc_id, "name": name, "scope": d["scope"]}
    info = {"name": name, "total": st["poles_total"], "located": st["poles_on_map"], "dtcs": st["dtcs"],
            "dtc_xy": st["dtcs"] - st["dtcs_without_coordinates"], "lines": st["connections_drawn"], "orphan": st["orphan_poles"], "ht": st["by_kind"]["HT"], "lt": st["by_kind"]["LT"], "both": st["by_kind"]["HT+LT"]}
    return req, info


def _unmatched(what, word, ctx, lang):
    """The user named a feeder/DTC that does not exist: say so and offer the closest real ones - never fall back to a wider scope."""
    sub = (ctx.get("substation") or {}).get("id")
    if what == "substation":
        rows = db.records("""SELECT name FROM sub_stations ss WHERE is_delete = 0 AND (EXISTS (SELECT 1 FROM feeders f WHERE f.sub_station_id = ss.id AND f.is_delete = 0)
                              OR EXISTS (SELECT 1 FROM distribution_transformer_master m WHERE m.sub_station_id = ss.id AND m.is_delete = 0)) ORDER BY name LIMIT 12""")
    elif what == "feeder":
        rows = db.records("SELECT name FROM feeders WHERE is_delete = 0 AND (:s IS NULL OR sub_station_id = :s) ORDER BY name LIMIT 12", {"s": sub})
    else:
        rows = db.records("SELECT dtc_name AS name FROM distribution_transformer_master WHERE is_delete = 0 AND dtc_name ILIKE :q ORDER BY dtc_name LIMIT 8", {"q": f"%{word[:4]}%"})
    msg = f"I couldn't find a {what} matching \"{word}\" in the database, so I haven't answered for a wider scope."
    if rows:
        msg += (" Available " + what + "s" + (f" in {ctx['substation']['name']}" if sub and what == "feeder" else " with network data" if what == "substation" else "") + ":\n" + "\n".join(f"• {r['name']}" for r in rows))
    return msg


def _has_condition(text):
    """A filter the fixed answers cannot honour. "where is X" and "that are in X" only locate something."""
    plain = re.sub(r"\bwhere (?:is|are)\b|\bwhere (?:the )?poles (?:is|are)\b|\b(?:that|which) (?:is|are) (?=(?:in|under|on|of|at)\b)", " ", text)
    return bool(COND_WORDS.search(plain))


def _unsupported_filter(out):
    out["evidence"] = specialists.evidence("Network queries", "No verified result",
        ["Could not apply the requested filter"], ["Show pole condition breakdown", "Count HT poles taller than 9 m"])
    return ("I couldn't verify this filter against the database. Please specify the field, value and scope. "
            "For example, try **Count HT poles taller than 9 m**.")


def _filtered_query(out, scoped):
    if config.LLM_PROVIDER != "ollama" or not local_llm.available():
        return _unsupported_filter(out)
    out.update(prefer_llm=True, llm_no_ctx=not scoped)
    return None


def rule_answer(message: str, lang: str, session: dict, out: dict):
    text = _rule_answer(message, lang, session, out)
    note = out.pop("note", None)
    return text + note if text and note else text


def _rule_answer(message: str, lang: str, session: dict, out: dict):
    ctx = session["ctx"]
    text = to_english_keywords(message).lower()
    kinds = _kinds_in(text)

    # a specific pole by NIN ("4675/044211/201/HT/PL/054") or painted pole number ("pole number 123")
    ident = _pole_ident(message)
    if ident:
        r = _pole_answer(ident, session, out)
        if r:
            return r

    kind, ents, ambiguous = find_scope(text, ctx)
    ref = re.search(r"\b(?:this|that|the same|selected|current)\s+(feeder|dtc|transformer|sub[- ]?station)\b", text)
    if ref and not ents:                  # "this feeder" but nothing was selected earlier: ask, never widen to the whole network
        k = {"transformer": "DTC"}.get(ref.group(1), "substation" if ref.group(1).startswith("sub") else ref.group(1))
        return f"No {k} has been selected in this conversation yet. Tell me which one (name or code), e.g. \"how many poles in 11KV CHETNA feeder\"."

    # underground cables: whole database, or the substation / feeder / DTC named in this message
    if UG_WORDS.search(text) and not ambiguous:
        own = ents[0] if ents and not ents[0].get("from_ctx") else None
        return _underground_answer(kind if own else None, own, session, out)

    # org-scoped generic question ("substations in Jalna division") -> schema-aware counting engine
    if re.search(r"\b(division|circle|region|zone|sub[- ]?division)\b", text) and re.search(r"\b(in|under|of|by|per|each)\b", text):
        r = _nl2sql(message)
        if r:
            out["generic_sql"] = r["sql"]
            return r["text"]

    if ambiguous and ents:
        out["table"] = _tbl(["id", "name", "code"], [[e["id"], e["name"], e.get("code")] for e in ents])
        extra = (lambda e: f", feeder {_feeder_of(e['id'])}") if kind == "dtc" else (lambda e: "")
        return t("ambiguous", lang, kind=kind) + "\n" + "\n".join(f"• **{e['name']}** (code {e.get('code')}{extra(e)}, id {e['id']})" for e in ents)

    named = re.search(r"\b(?!(?:all|the|each|every|this|that|its|their|of|in|under|which|any|show|give|list|me|total|count|how|many|and|for|on|by|per|no|with|same|selected|particular|a|an|my|our|current|whole|entire|same|other|next|previous|count|find|list|display|number|numbers|get|are|is|there|what|where|have|has|ht|lt|connected|outgoing|incoming)\b)[a-z0-9][a-z0-9\-]{2,}\s+(feeder|dtc|sub[- ]?stations?)\b", text)
    if (not ents or ents[0].get("from_ctx")) and named:
        nk = "substation" if named.group(1).startswith("sub") else named.group(1)
        return _unmatched(nk, named.group(0).rsplit(None, 1)[0], ctx, lang)       # a name was typed but matched nothing

    wants_map = re.search(r"\b(map|maps|location|locations|coordinates|latitude|longitude|gis)\b", text)
    wants_diagram = re.search(r"\b(diagram|graph|visuali[sz]e|topology|draw|picture|chart of)\b", text) and not wants_map
    wants_issues = re.search(r"\b(orphan|orphans|disconnect\w*|unconnected|missing|broken|dangling|isolated|not connected|gaps?)\b", text)
    wants_hier = re.search(r"\b(hierarchy|complete|end[- ]to[- ]end|last (connected )?pole|full network|entire|everything)\b", text)

    # ---- no named entity: dashboard-style totals or generic engine
    # a condition the fixed totals cannot honour ("more than 5 feeders", "poles that have ...", "older than") goes to the SQL path
    # rather than being answered with an unfiltered total
    if not ents and (_has_condition(text) or ATTR_WORDS.search(text)) and not (wants_map or wants_diagram or wants_hier or wants_issues):
        return _filtered_query(out, scoped=False)
    if not ents:
        if wants_map or wants_diagram or wants_issues or wants_hier:
            return t("need_entity", lang)
        cat = re.search(r"\b(ht\s*(?:\+|and|&)\s*lt|ht|lt|high tension|low tension)\b", text)
        if kinds["pole"] and cat and re.search(r"\b(how many|total|count|number of)\b", text):
            want = {"high tension": "HT", "low tension": "LT"}.get(cat.group(1), re.sub(r"\s*(\+|and|&)\s*", "+", cat.group(1)).upper())
            rows = db.records(f"""SELECT {net.KIND} AS kind, count(*) AS n FROM pole_asset p
                                  JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE GROUP BY 1""")
            c = {r["kind"]: r["n"] for r in rows}
            out["table"] = _tbl(["pole kind", "poles"], [[k, c.get(k, 0)] for k in ("HT", "HT+LT", "LT", "UNSPECIFIED")])
            extra = f" Including HT+LT poles (which carry HT too): **{c.get('HT', 0) + c.get('HT+LT', 0):,}**." if want == "HT" else \
                    f" Including HT+LT poles (which carry LT too): **{c.get('LT', 0) + c.get('HT+LT', 0):,}**." if want == "LT" else ""
            return (f"There are **{c.get(want, 0):,} {want} poles** in the whole database (live records)." + extra +
                    f"\nAll poles: {sum(c.values()):,} — HT {c.get('HT', 0):,}, HT+LT {c.get('HT+LT', 0):,}, LT {c.get('LT', 0):,}, unspecified {c.get('UNSPECIFIED', 0):,}.")
        if re.search(r"\b(how many|total|count|number of|show|list)\b", text) and (kinds["substation"] or kinds["feeder"] or kinds["dtc"] or kinds["pole"]):
            r = _nl2sql(message)
            if r:
                out["generic_sql"] = r["sql"]
                return r["text"]
        return None

    ent = ents[0]
    if ent.get("from_ctx") and not DOMAIN_WORDS.search(text):
        return None                     # nothing about the network in this message: don't answer it with the previous entity
    if not ent.get("from_ctx"):
        own = set(net._norm(ent["name"]))
        kinds = _kinds_in(" ".join(w for w in re.findall(r"\S+", text) if re.sub(r"\W", "", w) not in own))
    if ent.get("also"):
        out["note"] = ("\n\n_Note: other substations with a similar name (" + "; ".join(ent["also"]) +
                       ") exist in the database but have no feeders, DTCs or poles, so I used **" + ent["name"] + "**._")
    if kind == "dtc" and len(ents) > 1 and not (kinds["pole"] or wants_diagram or wants_issues or wants_hier):
        out["table"] = _tbl(["id", "name", "code", "feeder"], [[e["id"], e["name"], e.get("code"), _feeder_of(e["id"])] for e in ents])
        return t("ambiguous", lang, kind="DTC") + "\n" + "\n".join(f"• **{e['name']}** — code {e.get('code')}, feeder {_feeder_of(e['id'])} (id {e['id']})" for e in ents)

    ctx[kind] = {"id": ent["id"], "name": ent["name"]}
    sid = _sub_of(kind, ent)
    # attribute filters / aggregates the fixed intents don't model -> let the local model write the SQL, with the entity as context
    own_words = set(net._norm(ent["name"]))
    rest = " ".join(w for w in re.findall(r"\S+", text) if re.sub(r"\W", "", w) not in own_words)
    if (ATTR_WORDS.search(rest) or _has_condition(rest)) and not (wants_map or wants_diagram or wants_issues or wants_hier):
        out["filter_kind"] = kind
        return _filtered_query(out, scoped=True)
    if sid:
        info = net.substation_info(sid)
        if info:
            ctx["substation"] = {"id": info["id"], "name": info["name"]}

    ht = bool(re.search(r"\bht\b|high[- ]tension", text))          # not "11kv": feeder names contain it
    lt = bool(re.search(r"\blt\b|low[- ]tension", text))
    kfilter = "HT" if ht and not lt else ("LT" if lt and not ht else None)

    if RANK_WORDS.search(text) and sid and kind in ("substation", "feeder") and not (wants_map or wants_diagram or wants_issues or wants_hier):
        r = _rank_answer(kind, ent, sid, text, kinds, out)
        if r:
            return r

    if wants_map:
        if not sid:
            return t("need_entity", lang)
        res = _map_payload(sid, ent["id"] if kind == "feeder" else None, ent["id"] if kind == "dtc" else None, session)
        if not res:
            return t("need_entity", lang)
        if kind == "substation":          # every feeder of the substation: pole counts by type per feeder
            tr = net.substation_tree(sid)
            rows = [[f["name"], f["dtc_count"], f["poles"]["HT"], f["poles"]["LT"], f["poles"]["HT+LT"], f["poles"]["total"]] for f in tr["feeders"]]
            rows.append(["TOTAL", *[sum(r[i] for r in rows) for i in range(1, 6)]])
            out["table"] = _tbl(["feeder", "DTCs", "HT poles", "LT poles", "HT+LT poles", "total poles"], rows)
        out["map"] = {**res[0], "kinds": ([k for k, w in (("HT", ht), ("LT", lt)) if w] or None)}
        return t("map", lang, **res[1])

    if wants_diagram:
        if not sid:
            return t("need_entity", lang)
        name = net.substation_info(sid)["name"]
        out["diagram"] = {"substation_id": sid, "name": name, "focus_dtc_id": ent["id"] if kind == "dtc" else None,
                          "focus_feeder_id": ent["id"] if kind == "feeder" else None}
        return t("diagram", lang, name=name) + "\n" + _overview_text(sid, lang)

    if wants_issues:
        if kind == "dtc":
            d = net.dtc_detail(ent["id"], page_size=500)
            from collections import Counter
            c = Counter(p["status"] for p in d["poles"])
            rows = [[p["nin"], p["pole_no"], p["kind"], p["status"]] for p in d["poles"] if p["status"] != "connected"]
            out["table"] = _tbl(["NIN", "pole no", "kind", "status"], rows[:200])
            return (f"DTC **{d['dtc']['name']}** (feeder {d['dtc']['feeder']}): {d['total']} poles — " +
                    ", ".join(f"{v} {k}" for k, v in c.items()) +
                    ("" if d["asset_id"] else ". This DTC has no matching transformer asset, so physical connectivity to it cannot be verified.") +
                    ("\n(Showing only poles that are not connected.)" if rows else ""))
        if not sid:
            return t("need_entity", lang)
        r = net.substation_issues(sid)
        lines = [t("issues", lang, name=r["substation"])]
        labels = {"orphan_poles": "Orphan poles (no incoming or outgoing connections)", "poles_not_linked_to_feeder_or_dtc": "Poles linked to neither feeder nor DTC",
                  "dtcs_without_poles": "DTCs with no poles assigned", "dtcs_without_transformer_asset": "DTCs without a transformer asset",
                  "dtcs_without_feeder": "DTCs without a feeder", "feeders_without_dtc": "Feeders with no DTC",
                  "deleted_connections_touching_substation": "Deleted (soft) connections touching this substation"}
        rows = []
        for k, lab in labels.items():
            lines.append(f"• **{lab}:** {n_(r[k]['count'])}")
            for ex in r[k].get("examples", [])[:25]:
                rows.append([lab, ex.get("nin") or ex.get("name"), ex.get("pole_no") or ex.get("code")])
        out["table"] = _tbl(["issue", "NIN / name", "pole no / code"], rows)
        return "\n".join(lines)

    if wants_hier and sid and kind == "substation":
        return _hierarchy_answer(sid, session, out)

    if wants_hier and sid:
        tree = net.substation_tree(sid)
        out["diagram"] = {"substation_id": sid, "name": tree["substation"]["name"]}
        i = tree["substation"]
        path = " → ".join(x for x in [i["region"], i["zone"], i["circle"], i["division"], i["sub_division"], i["bu"] and f"BU {i['bu']}"] if x)
        lines = [f"**Hierarchy of {i['name']}**", f"Org path: {path or 'not recorded'} → **{i['name']}**", ""]
        for f in tree["feeders"]:
            lines.append(f"• Feeder **{f['name']}** — {f['dtc_count']} DTCs, {f['poles']['total']} poles ({f['poles']['HT']} HT, {f['poles']['LT']} LT)")
        lines.append("\n" + _overview_text(sid, lang))
        out["table"] = _tbl(["feeder", "code", "DTCs", "HT poles", "LT poles", "total poles"],
                            [[f["name"], f["code"], f["dtc_count"], f["poles"]["HT"], f["poles"]["LT"], f["poles"]["total"]] for f in tree["feeders"]])
        return "\n".join(lines)

    if kind == "dtc" and (re.search(r"\b(feed|feeds|fed|feeding|supply|supplies|source|tap)\b", text) or (ht and kinds["pole"] and not lt)):
        h = hierarchy.dtc_lt_poles(ent["id"], page_size=1)
        fb = h["fed_by_ht_poles"]
        d0 = h["dtc"]
        if not d0["asset_id"]:
            return (f"DTC **{d0['name']}** (code {d0['code']}, feeder {d0['feeder']}) has no transformer asset in the database, "
                    "so the HT pole feeding it cannot be determined from recorded connections.")
        if not fb:
            return (f"No connection record joins DTC **{d0['name']}** (code {d0['code']}, feeder {d0['feeder']}) to an HT pole, "
                    "so the database does not say which HT pole feeds it.")
        out["table"] = _tbl(["HT pole NIN", "pole no", "kind", "latitude", "longitude"], [[x["nin"], x["pole_no"], x["kind"], x["lat"], x["lon"]] for x in fb])
        res = _map_payload(d0["sub_station_id"], None, ent["id"], session)
        if res:
            out["map"] = {**res[0], "focus_asset_id": fb[0]["asset_id"]}
        return (f"DTC **{d0['name']}** (code {d0['code']}, feeder **{d0['feeder']}**) is fed from **{len(fb)}** HT pole(s) by recorded connection: "
                + ", ".join(f"**{x['nin'] or x['pole_no']}**" for x in fb) + f". It has **{n_(h['lt_total'])}** LT poles.")

    if kind == "feeder" and ht and not lt and kinds["pole"] and not kinds["dtc"]:
        h = hierarchy.feeder_ht_poles(ent["id"], page_size=300)
        rows = [[p["nin"], p["pole_no"], p["kind"], p["pole_type"], p["pole_condition"], p["latitude"], p["longitude"], p["connections"],
                 ", ".join(x["name"] for x in p["feeds_dtcs"]) or "–"] for p in h["poles"]]
        out["table"] = _tbl(["NIN", "pole no", "kind", "type", "condition", "latitude", "longitude", "connections", "feeds DTC"], rows, h["total"] > len(rows))
        res = _map_payload(_sub_of("feeder", ent), ent["id"], None, session)
        if res:
            out["map"] = {**res[0], "kinds": ["HT"]}
        feeding = sum(1 for p in h["poles"] if p["feeds_dtcs"])
        return (f"Feeder **{h['feeder']['name']}** ({h['feeder']['substation']}) has **{n_(h['total'])}** HT poles on its line "
                f"(HT and HT+LT poles not assigned to a DTC). {n_(feeding)} of the listed poles feed a DTC through a recorded connection."
                + (f"\nShowing {len(rows)} of {n_(h['total'])}." if h["total"] > len(rows) else ""))

    if kind == "dtc":
        d = net.dtc_detail(ent["id"], page_size=100, kind=kfilter)
        c = d["counts"]
        out["table"] = _tbl(["NIN", "pole no", "kind", "type", "condition", "status"],
                            [[p["nin"], p["pole_no"], p["kind"], p["pole_type"], p["pole_condition"], p["status"]] for p in d["poles"]], d["total"] > len(d["poles"]))
        base = t("dtc_poles", lang, name=d["dtc"]["name"], code=d["dtc"]["code"], n=n_(c["total"]), ht=n_(c["HT"]), lt=n_(c["LT"]), both=n_(c["HT+LT"]), unk=n_(c["UNSPECIFIED"]))
        return base + f"\nFeeder: **{d['dtc']['feeder']}**, substation: **{d['dtc']['substation']}**." + \
            _conn_note(d, lang) + (f"\nShowing {len(d['poles'])} of {d['total']}{(' ' + kfilter) if kfilter else ''} poles." if kinds["pole"] else "")

    if not sid:
        return t("need_entity", lang)
    tree = net.substation_tree(sid)

    if kind == "feeder":
        f = next((x for x in tree["feeders"] if x["id"] == ent["id"]), None)
        if not f:
            return t("not_found", lang, kind="feeder", q=ent["name"])
        p, pd = f["poles"], f["poles_direct"]
        if kinds["pole"] and not kinds["dtc"]:
            fp = net.feeder_poles(ent["id"], kfilter)
            out["table"] = _tbl(["NIN", "pole no", "kind", "type", "condition", "DTC"],
                                [[x["nin"], x["pole_no"], x["kind"], x["pole_type"], x["pole_condition"], x["dtc"]] for x in fp["poles"]], fp["total"] > len(fp["poles"]))
            lab = (kfilter + " ") if kfilter else ""
            return (f"Feeder **{f['name']}** ({tree['substation']['name']}) has **{n_(fp['total'])}** {lab}poles"
                    f" (feeder total: {n_(p['total'])} — {n_(p['HT'])} HT, {n_(p['LT'])} LT, {n_(p['HT+LT'])} HT+LT)."
                    + (f"\nShowing {len(fp['poles'])} of {n_(fp['total'])}." if fp["total"] > len(fp["poles"]) else ""))
        rows = [[d["id"], d["name"], d["code"], d["poles"]["HT"], d["poles"]["LT"], d["poles"]["HT+LT"], d["poles"]["total"], d["orphan_poles"]] for d in f["dtcs"]][:200]
        assigned = {k: sum(d["poles"][k] for d in f["dtcs"]) for k in ("HT", "LT", "HT+LT", "total")}
        rows.append(["–", "Feeder line itself (poles not assigned to any DTC)", "–", pd["HT"], pd["LT"], pd["HT+LT"], pd["total"], "–"])
        rows.append(["", "TOTAL on feeder", "", p["HT"], p["LT"], p["HT+LT"], p["total"], ""])
        out["table"] = _tbl(["id", "DTC", "code", "HT poles", "LT poles", "HT+LT poles", "total poles", "orphan poles"], rows)
        return (t("dtcs", lang, n=n_(f["dtc_count"]), scope=f"feeder **{f['name']}** ({tree['substation']['name']})") +
                f"\nPoles on this feeder: **{n_(p['total'])}** — {n_(p['HT'])} HT, {n_(p['LT'])} LT, {n_(p['HT+LT'])} HT+LT."
                f"\n• Assigned to the DTCs above: **{n_(assigned['total'])}** ({n_(assigned['HT'])} HT, {n_(assigned['LT'])} LT, {n_(assigned['HT+LT'])} HT+LT)."
                f"\n• On the feeder line itself, not assigned to any DTC: **{n_(pd['total'])}** ({n_(pd['HT'])} HT, {n_(pd['LT'])} LT, {n_(pd['HT+LT'])} HT+LT)."
                + ("\nHT poles carry the feeder's 11 kV line, so they are normally attached to the feeder rather than to a single DTC; that is why the DTC rows show few or no HT poles." if pd["HT"] and not assigned["HT"] else ""))

    # substation scope
    if kinds["feeder"] and not kinds["dtc"] and not kinds["pole"]:
        out["table"] = _tbl(["id", "feeder", "code", "DTCs", "HT poles", "LT poles", "total poles"],
                            [[f["id"], f["name"], f["code"], f["dtc_count"], f["poles"]["HT"], f["poles"]["LT"], f["poles"]["total"]] for f in tree["feeders"]])
        return t("feeders", lang, name=tree["substation"]["name"], n=len(tree["feeders"])) + "\n" + \
            "\n".join(f"• **{f['name']}** — {f['dtc_count']} DTCs, {f['poles']['total']} poles" for f in tree["feeders"])
    if kinds["dtc"] and not kinds["pole"]:
        line_rows = [["–", "Feeder line itself (poles not assigned to any DTC)", "–", f["name"], f["poles_direct"]["HT"], f["poles_direct"]["LT"],
                      f["poles_direct"]["HT+LT"], f["poles_direct"]["total"]] for f in tree["feeders"] if f["poles_direct"]["total"]]
        dtc_rows = [[d["id"], d["name"], d["code"], f["name"], d["poles"]["HT"], d["poles"]["LT"], d["poles"]["HT+LT"], d["poles"]["total"]]
                    for f in tree["feeders"] for d in f["dtcs"]]
        rows = dtc_rows + line_rows
        tot = [sum(r[i] for r in rows) for i in (4, 5, 6, 7)]
        out["table"] = _tbl(["id", "DTC", "code", "feeder", "HT poles", "LT poles", "HT+LT poles", "total poles"],
                            (dtc_rows + line_rows + [["", "TOTAL", "", "", *tot]])[:400], len(rows) > 399)
        a = [sum(r[i] for r in dtc_rows) for i in (4, 5, 6, 7)]
        ln = [sum(r[i] for r in line_rows) for i in (4, 5, 6, 7)]
        return (t("dtcs", lang, n=n_(len(dtc_rows)), scope=f"**{tree['substation']['name']}** ({len(tree['feeders'])} feeders)") +
                f" ({n_(sum(1 for r in dtc_rows if r[7] == 0))} have no poles assigned)" +
                f"\nPoles in this substation: **{n_(tot[3])}** — {n_(tot[0])} HT, {n_(tot[1])} LT, {n_(tot[2])} HT+LT."
                f"\n• Assigned to DTCs: **{n_(a[3])}** ({n_(a[0])} HT, {n_(a[1])} LT, {n_(a[2])} HT+LT)."
                f"\n• On the feeder lines, not assigned to any DTC: **{n_(ln[3])}** ({n_(ln[0])} HT, {n_(ln[1])} LT, {n_(ln[2])} HT+LT) — listed as one row per feeder at the end of the table.")
    return _overview_text(sid, lang, bullets=True, out=out)


DOMAIN_WORDS = re.compile(r"\b(poles?|feeders?|dtcs?|transformers?|sub[- ]?stations?|ht|lt|connect\w*|map|diagram|hierarchy|network|"
                          r"its?|their|them|this|that|those|these|same|there|count|how many|list|show|total|location|where|orphan\w*|"
                          r"nin|code|capacity|condition|height|details?|summary|which|more|also|and)\b")
RANK_WORDS = re.compile(r"\b(most|highest|maximum|max|top|largest|biggest|least|fewest|lowest|minimum|min|smallest)\b")


UG_WORDS = re.compile(r"\b(underground|under[- ]ground|ug)\b|\bcables?\b")
_UG_SCOPE = {"substation": "s.substation_id = :i", "dtc": "s.dtc_id = :i",
             "feeder": "COALESCE(CASE WHEN m.is_delete = 0 THEN m.feeder_id END, s.feeder_id) = :i"}


def _underground_answer(kind, ent, session, out):
    """Underground connections = live asset_connections whose connection_type starts with 'Underground'."""
    where, params = "TRUE", {}
    if kind in _UG_SCOPE:
        where, params = _UG_SCOPE[kind], {"i": ent["id"]}
        session["ctx"][kind] = {"id": ent["id"], "name": ent["name"]}
    rows = db.records(f"""
        WITH ug AS (
          SELECT c.id, c.connection_type, NULLIF(c.voltage_level, '') AS kv, c.cable_master_id,
                 bool_and(a.latitude IS NOT NULL AND a.latitude <> 0) AS located
          FROM asset_connections c
          JOIN assets a ON a.id IN (c.from_asset_id, c.to_asset_id)
          LEFT JOIN sites s ON s.id = a.site_id
          LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id
          WHERE {net.ACTIVE_CONN} AND c.connection_type ILIKE 'underground%'
          GROUP BY c.id, c.connection_type, c.voltage_level, c.cable_master_id
          HAVING bool_or({where}))
        SELECT ug.connection_type, COALESCE(ug.kv || ' kV', cb.cable_type || ' cable', 'not recorded') AS level,
               count(*) AS connections, count(cb.id) AS with_cable_record, round(sum(cb.section_length)::numeric, 1) AS cable_length_m,
               count(*) FILTER (WHERE NOT ug.located) AS unlocated
        FROM ug LEFT JOIN cable cb ON cb.id = ug.cable_master_id
        GROUP BY 1, 2 ORDER BY 3 DESC""", params)
    total = sum(r["connections"] for r in rows)
    scope = f"{kind} **{ent['name']}**" if kind else "the whole database"
    if not total:
        return f"No underground connections are recorded for {scope} (asset_connections.connection_type 'Underground…')."
    out["table"] = _tbl(["connection type", "voltage / cable", "connections", "with cable record", "cable length (m)"],
                        [[r["connection_type"], r["level"], r["connections"], r["with_cable_record"], r["cable_length_m"]] for r in rows])
    sub = _sub_of(kind, ent) if kind else None
    if sub:
        res = _map_payload(sub, ent["id"] if kind == "feeder" else None, ent["id"] if kind == "dtc" else None, session)
        if res:
            out["map"] = res[0]
    lines = "\n".join(f"• {r['connection_type']} ({r['level']}): **{r['connections']}**" for r in rows)
    unloc = sum(r["unlocated"] for r in rows)
    lines += (f"\n\n{unloc} of them {"has" if unloc == 1 else "have"} an end with no coordinates in the database, so they cannot be drawn on the map." if unloc else "")
    return (f"**{total}** underground connection(s) are recorded for {scope}:\n{lines}\n\n"
            + ("They are drawn as dashed lines on the map (pink = HT, cyan = LT)." if sub else
               "Open a substation on the GIS map to see them as dashed lines (pink = HT, cyan = LT)."))


def _rank_answer(kind, ent, sid, text, kinds, out):
    """'Which DTC / feeder has the most (or fewest) LT poles / HT poles / DTCs / orphan poles?' answered from the hierarchy counts."""
    tree = net.substation_tree(sid)
    asc = bool(re.search(r"\b(least|fewest|lowest|minimum|min|smallest)\b", text))
    m = re.search(r"\bwhich\s+(dtc|transformer|feeder)", text)
    target = ("feeder" if m.group(1) == "feeder" else "dtc") if m else ("dtc" if kind == "feeder" or kinds["dtc"] else "feeder")
    if target == "feeder" and kind == "feeder":
        return None
    lt, ht = re.search(r"\blt\b|low[- ]tension", text), re.search(r"\bht\b|high[- ]tension", text)
    if target == "feeder":
        items = tree["feeders"]
        name = lambda x: x["name"]
        if kinds["dtc"] and not kinds["pole"]:
            label, val = "DTCs", lambda x: x["dtc_count"]
        elif lt and not ht:
            label, val = "LT poles", lambda x: x["poles"]["LT"] + x["poles"]["HT+LT"]
        elif ht and not lt:
            label, val = "HT poles", lambda x: x["poles_direct"]["HT"] + x["poles_direct"]["HT+LT"]
        else:
            label, val = "poles", lambda x: x["poles"]["total"]
        scope = f"substation **{tree['substation']['name']}**"
    else:
        items = [d for f in tree["feeders"] for d in f["dtcs"] if kind == "substation" or f["id"] == ent["id"]]
        name = lambda x: f"{x['name']} ({x['code']})"
        if re.search(r"\borphan", text):
            label, val = "orphan poles", lambda x: x["orphan_poles"]
        elif ht and not lt:
            label, val = "HT poles", lambda x: x["poles"]["HT"] + x["poles"]["HT+LT"]
        elif lt and not ht:
            label, val = "LT poles", lambda x: x["poles"]["LT"] + x["poles"]["HT+LT"]
        else:
            label, val = "poles", lambda x: x["poles"]["total"]
        scope = f"feeder **{ent['name']}**" if kind == "feeder" else f"substation **{tree['substation']['name']}**"
    if not items:
        return f"There are no {target}s recorded under {scope}."
    ranked = sorted(items, key=lambda x: (val(x), name(x)) if asc else (-val(x), name(x)))
    best = val(ranked[0])
    top = [x for x in ranked if val(x) == best]
    out["table"] = _tbl([target.upper() if target == "dtc" else "feeder", label], [[name(x), val(x)] for x in ranked[:25]], len(ranked) > 25)
    word = "fewest" if asc else "most"
    who = ", ".join(f"**{name(x)}**" for x in top[:5]) + (f" and {len(top) - 5} more" if len(top) > 5 else "")
    return (f"Among the {len(items)} {target.upper() + 's' if target == 'dtc' else 'feeders'} under {scope}, {who} "
            f"{'has' if len(top) == 1 else 'have'} the {word} {label}: **{n_(best)}**.")


COND_WORDS = re.compile(r"\b(more|less|fewer|greater|higher|lower|older|newer|larger|smaller|bigger) than\b|\b(at least|at most|exceed\w*|equal to|between|"
                        r"having|whose|that (?:have|has|are|is|do|does)|which (?:have|has|do|does)|where|with (?:more|less|no|zero|over|under)|"
                        r"(?:over|under|above|below) \d+)\b")
ATTR_WORDS = re.compile(r"\b(rusted|rust|damaged|broken|bend|bent|leaning|tilt\w*|good|bad|poor|condition|height|tall|metres?|meters?|"
                        r"structure|material|average|avg|mean|sum|maximum|minimum|oldest|newest|installed|installation|year|capacity|kva|"
                        r"phase|make|manufacturer|rsj|psc|rail|steel|cement|earth\w*|stay|guarding|cross[- ]?arm|insulator|street ?light)\b")
_NIN = re.compile(r"(?<![\w/])([A-Za-z0-9-]+(?:/[A-Za-z0-9-]+){3,})(?![\w/])")
_POLE_NO = re.compile(r"\bpole\s*(?:number|no\.?|num|#)\s*[:=]?\s*([A-Za-z0-9/-]+)", re.I)


def _pole_ident(message: str):
    m = _NIN.search(message)
    if m:
        return m.group(1)
    m = _POLE_NO.search(message)
    return m.group(1) if m else None


def _pole_answer(ident: str, session: dict, out: dict):
    rows = hierarchy.pole_detail(ident)
    if not rows:
        return f"No live pole with NIN or pole number **{ident}** exists in the database."
    if len(rows) > 1:
        out["table"] = _tbl(["NIN", "pole no", "kind", "substation", "feeder", "DTC"], [[r["nin"], r["pole_no"], r["kind"], r["substation"], r["feeder"], r["dtc"]] for r in rows])
        return f"**{len(rows)}** poles match **{ident}**. Give the full NIN to pick one."
    p = rows[0]
    ctx = session["ctx"]
    if p["substation_id"]:
        ctx["substation"] = {"id": p["substation_id"], "name": p["substation"]}
    if p["feeder_id"]:
        ctx["feeder"] = {"id": p["feeder_id"], "name": p["feeder"]}
    if p["dtc_id"]:
        ctx["dtc"] = {"id": p["dtc_id"], "name": p["dtc"]}
    place = " → ".join(x for x in [p["substation"], p["feeder"] and f"feeder {p['feeder']}",
                                   p["dtc"] and f"DTC {p['dtc']} ({p['dtc_code']})"] if x) or "not linked to a substation, feeder or DTC"
    nb = p["neighbours"]
    out["table"] = _tbl(["connected to (NIN)", "asset type", "pole kind", "connection"],
                        [[x["nin"], x["type"], x["kind"] or "–", x["connection_type"]] for x in nb])
    if p["substation_id"]:
        res = _map_payload(p["substation_id"], None if p["dtc_id"] else p["feeder_id"], p["dtc_id"], session)
        if res:
            out["map"] = {**res[0], "focus_asset_id": p["asset_id"]}
    loc = f"{p['latitude']}, {p['longitude']}" if p["latitude"] is not None else "not recorded"
    return (f"**{p['kind']} pole {p['nin']}**" + (f" (painted no. {p['pole_no']})" if p["pole_no"] else "") +
            f"\nPosition in the network: {place}"
            f"\nType: {p['pole_type'] or '–'} · structure: {p['pole_structure'] or '–'} · height: {p['pole_height'] or '–'} m · condition: {p['pole_condition'] or '–'} · voltage: {p['voltage_level'] or '–'}"
            f"\nLocation (lat, lon): {loc}" +
            f"\nConnections: **{len(nb)}**" + ("" if nb else " (no connection record — connection unknown)") +
            (("\nFeeds DTC: " + ", ".join(f"**{x['name']}** ({x['code']})" for x in p["feeds_dtcs"])) if p["feeds_dtcs"] else ""))


def _hierarchy_answer(sid: int, session: dict, out: dict):
    h = hierarchy.substation_hierarchy(sid)
    i, tt = h["substation"], h["totals"]
    path = " → ".join(x for x in [i["region"], i["zone"], i["circle"], i["division"], i["sub_division"], i["bu"] and f"BU {i['bu']}"] if x)
    lines = [f"**Hierarchy of {i['name']}** (Substation → Feeder → HT pole → DTC → LT pole)",
             f"Org path: {path or 'not recorded'}",
             f"Totals: **{tt['feeders']}** feeders · **{n_(tt['ht_poles'])}** HT poles ({n_(tt['ht_poles_feeding_dtcs'])} feed a DTC) · "
             f"**{n_(tt['dtcs'])}** DTCs ({n_(tt['dtcs_linked_to_ht_pole'])} linked to an HT pole) · **{n_(tt['lt_poles_on_dtcs'])}** LT poles on DTCs"
             + (f" · {n_(tt['lt_poles_without_dtc'])} LT poles with no DTC recorded" if tt["lt_poles_without_dtc"] else "") +
             f" · {n_(tt['poles_total'])} poles in all.", ""]
    for f in h["feeders"]:
        lines.append(f"• Feeder **{f['name']}** — {n_(f['ht_poles'])} HT poles → {f['dtc_count']} DTCs ({f['dtcs_linked_to_ht_pole']} fed by a recorded HT pole) → {n_(f['lt_poles_on_dtcs'])} LT poles")
    if h["dtcs_without_feeder"]:
        lines.append(f"• {len(h['dtcs_without_feeder'])} DTCs have no feeder recorded.")
    lines.append("\nHT pole → DTC links come only from recorded connections; a DTC with no such record is reported as not linked.")
    out["table"] = _tbl(["feeder", "code", "HT poles", "HT poles feeding DTCs", "DTCs", "DTCs linked to HT pole", "LT poles on DTCs", "LT poles without DTC", "total poles"],
                        [[f["name"], f["code"], f["ht_poles"], f["ht_poles_feeding_dtcs"], f["dtc_count"], f["dtcs_linked_to_ht_pole"],
                          f["lt_poles_on_dtcs"], f["lt_poles_without_dtc"], f["poles_total"]] for f in h["feeders"]] +
                        [["TOTAL", "", tt["ht_poles"], tt["ht_poles_feeding_dtcs"], tt["dtcs"], tt["dtcs_linked_to_ht_pole"],
                          tt["lt_poles_on_dtcs"], tt["lt_poles_without_dtc"], tt["poles_total"]]])
    out["diagram"] = {"substation_id": sid, "name": i["name"]}
    out["hierarchy"] = {"substation_id": sid, "name": i["name"]}
    res = _map_payload(sid, None, None, session)
    if res:
        out["map"] = res[0]
    return "\n".join(lines)


def _ctx_text(session):
    c = session["ctx"]
    tbl = {"substation": "sub_stations", "feeder": "feeders", "dtc": "distribution_transformer_master"}
    parts = [f"{k} '{c[k]['name']}' -> {tbl[k]}.id = {c[k]['id']}" for k in ("substation", "feeder", "dtc") if c.get(k)]
    return "; ".join(parts)


_ID_FILTER = re.compile(r"\b(feeder_id|sub_station_id|substation_id|dtc_id|(?:feeders|sub_stations|distribution_transformer_master|f|ss|m|d)\.id)\)?\s*=\s*(\d+)", re.I)
_CAT_WORDS = re.compile(r"\b(ht|lt|high tension|low tension|category|categories|type|types|kind|kinds)\b", re.I)


def _sql_problems(sql: str, message: str, ctx_ids: set):
    """Checks the small local model gets wrong: invented ids and filters the question never asked for."""
    for col, val in _ID_FILTER.findall(sql):
        if int(val) not in ctx_ids:
            return (f"The filter {col} = {val} uses an id that is not one of the known entities. "
                    "Do not invent ids: filter by name with ILIKE, or use only the ids given as Known entities.")
    if re.search(r"coalesce\(\s*\w+\.dtc_id", sql, re.I):
        return ("COALESCE(s.dtc_id, ...) mixes a DTC id with a feeder id. A pole's feeder is COALESCE(m.feeder_id, s.feeder_id) "
                "with LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0.")
    if "pole_category" in sql and not _CAT_WORDS.search(message):
        return "The question does not ask about HT/LT pole categories: remove the pole_category filter."
    return None


def _filters_text(sql: str) -> str:
    """The WHERE conditions of a generated query, shown to the user so the scope of the number is never hidden."""
    try:
        import sqlglot
        tree = sqlglot.parse_one(sql, read="postgres")
        conds = [w.this.sql(dialect="postgres") for w in tree.find_all(sqlglot.exp.Where)]
        conds += ["HAVING " + h.this.sql(dialect="postgres") for h in tree.find_all(sqlglot.exp.Having)]
    except Exception:
        return ""
    return ("\n_Filters applied: " + " · ".join(f"`{c[:200]}`" for c in conds) + "_") if conds else "\n_No filter: computed over all matching records._"


def _repair_having_alias(sql: str, error: str):
    """Small models write HAVING feeder_count > 5 (an output alias); PostgreSQL needs the expression. Rewrite it, nothing else."""
    m = re.search(r'column "(\w+)" does not exist', error or "")
    if not m or not re.search(r"\bHAVING\b", sql, re.I):
        return None
    alias = m.group(1)
    d = re.search(r"((?:COUNT|SUM|AVG|MIN|MAX)\s*\((?:[^()]|\([^()]*\))*\))\s+AS\s+" + re.escape(alias) + r"\b", sql, re.I)
    if not d:
        return None
    head, _, tail = re.split(r"(\bHAVING\b)", sql, maxsplit=1, flags=re.I)
    return head + "HAVING" + re.sub(r"\b" + re.escape(alias) + r"\b", lambda _: d.group(1), tail)


def local_sql_answer(message: str, session: dict, out: dict, strict: bool = False, use_ctx=None):
    """Local model writes SQL -> sqlguard + sanity checks -> read-only execution -> answer built from the rows (one retry).
    strict=True: return None instead of an apology so the caller can fall back to the rule engine.
    Conversation context is given to the model only when the question refers back to it ("this feeder", "its poles")."""
    if use_ctx is None:
        use_ctx = strict or FOLLOW_UP.search(message)
    # A previous feeder and a newly selected DTC can have unrelated IDs.
    if strict and out.get("filter_kind"):
        kind = out["filter_kind"]
        session = {"ctx": {kind: session["ctx"][kind]}}
    ctx = _ctx_text(session) if use_ctx else ""
    ctx_ids = {v["id"] for k, v in session["ctx"].items() if k in ("substation", "feeder", "dtc") and v} if use_ctx else set()
    sql = local_llm.generate_sql(message, ctx)
    if not sql and strict:
        return None
    if not sql:
        return ("That question can't be answered from the network database (or I couldn't map it to its tables). "
                "Ask about substations, feeders, HT/LT poles, DTCs, connections, counts or locations.")

    def check(candidate):
        issue = _sql_problems(candidate, message, ctx_ids)
        if issue or not strict:
            return issue
        return specialists.check_filter(candidate, message, ctx_ids, out.get("filter_kind"))

    problem = check(sql)
    r = {"error": problem} if problem else run_user_sql(sql)
    if "error" in r and not problem:
        fixed = _repair_having_alias(sql, r["error"])
        if fixed and not check(fixed):
            r2 = run_user_sql(fixed)
            if "error" not in r2:
                r, sql = r2, fixed
    if "error" in r:
        sql2 = local_llm.generate_sql(message, ctx, previous_sql=sql, error=r["error"])
        problem = check(sql2) if sql2 else None
        r = ({"error": problem} if problem else run_user_sql(sql2)) if sql2 else r
    if "error" in r and strict:
        return None
    if "error" in r:
        return "I couldn't build a valid query for that question. Please rephrase it or name the substation, feeder or DTC."
    out["generic_sql"] = r["sql"]
    scope = [f"{k} **{v['name']}**" for k, v in session["ctx"].items()
             if k in ("substation", "feeder", "dtc") and v and use_ctx and re.search(rf"\b{v['id']}\b", r["sql"])]
    out["note"] = (f"\n_Scope: {', '.join(scope)} (from this conversation)._" if scope else "") + _filters_text(r["sql"])
    cols, rows = r["columns"], r["rows"]
    if not rows:
        return "The query ran on the database and returned **no matching records**, so there is no data for that question."
    out["table"] = _tbl(cols, rows, r["truncated"])
    if len(rows) == 1 and len(cols) == 1:
        return f"**{cols[0].replace('_', ' ')}: {n_(rows[0][0]) if isinstance(rows[0][0], int) and not isinstance(rows[0][0], bool) else rows[0][0]}**\n(computed by a query on the live database — see the SQL below)"
    if len(rows) == 1:
        return "Result from the live database:\n" + "\n".join(f"• **{c.replace('_', ' ')}:** {v if v is not None else '–'}" for c, v in zip(cols, rows[0]))
    return (f"The database returned **{n_(len(rows))}** rows" + (" (capped at the row limit)" if r["truncated"] else "") +
            " — see the table. The query was generated by the local model and validated as read-only before it ran.")


def _conn_note(d, lang):
    from collections import Counter
    if not d["poles"]:
        return ""
    c = Counter(p["status"] for p in d["poles"])
    if not d["asset_id"]:
        return "\nNo transformer asset is recorded for this DTC, so physical connectivity to it cannot be verified."
    scope = "" if d["total"] <= len(d["poles"]) else f" (of the {len(d['poles'])} listed)"
    return (f"\nPhysical connectivity{scope}: {c.get('connected', 0)} connected to the DTC's transformer, "
            f"{c.get('disconnected', 0)} disconnected from it, {c.get('orphan', 0)} orphan (no incoming or outgoing connections).")


def _feeder_of(dtc_id):
    return db.scalar("SELECT f.name FROM distribution_transformer_master m LEFT JOIN feeders f ON f.id = m.feeder_id WHERE m.id = :i", {"i": dtc_id})


def _overview_text(sid: int, lang: str, bullets=False, out=None):
    s = net.substation_summary(sid)
    p = s["poles"]
    head = t("overview", lang, name=s["substation"]["name"], feeders=n_(s["feeders"]), dtcs=n_(s["dtcs"]), poles=n_(p["total"]),
             ht=n_(p["HT"]), lt=n_(p["LT"]), both=n_(p["HT+LT"]), unk=n_(p["UNSPECIFIED"]))
    tail = t("connected", lang, c=n_(s["poles_connected"]), o=n_(s["poles_orphan"]))
    if out is not None:
        out["table"] = _tbl(["metric", "count"], [["feeders", s["feeders"]], ["DTCs", s["dtcs"]], ["poles (total)", p["total"]], ["HT poles", p["HT"]],
                                                  ["LT poles", p["LT"]], ["HT+LT poles", p["HT+LT"]], ["unspecified poles", p["UNSPECIFIED"]],
                                                  ["poles assigned to a DTC", s["poles_on_dtc"]], ["poles on feeder only", s["poles_feeder_only"]],
                                                  ["connected poles", s["poles_connected"]], ["orphan poles", s["poles_orphan"]]])
    return head + "\n" + tail


_NL = {}


def _nl2sql(message: str):
    from nl2sql import NL2SQL
    if "e" not in _NL:
        _NL["e"] = NL2SQL(db.engine())
    try:
        r = _NL["e"].answer(message)
    except Exception as e:
        log.warning("nl2sql failed: %s", e)
        return None
    if r and r.get("sql"):
        try:                       # same guard as every other free-form query: no sensitive tables
            sqlguard.validate(r["sql"], set(schema_ctx.all_tables()))
        except sqlguard.SQLRejected as e:
            log.warning("nl2sql result discarded: %s", e)
            return None
    return r


# ------------------------------------------------------------------------- entrypoint
SENSITIVE = re.compile(r"\b(users?|user ?names?|passwords?|passwd|otps?|log ?ins?|credentials?|auth\w*|tokens?|sessions?|"
                       r"e-?mails?|mobile (?:no|nos|numbers?)|phone (?:no|nos|numbers?)|contact numbers?)\b", re.I)
SQL_REQUEST = re.compile(r"\b(show|give|display|see|what)\b.*\b(sql|query|queries|tables? used)\b|\bsql (used|query)\b|एसक्यूएल", re.I)


def _tables_of(stmts):
    import sqlglot
    from sqlglot import exp
    seen = []
    for s in stmts:
        try:
            for tb in sqlglot.parse_one(s, read="postgres").find_all(exp.Table):
                if tb.name and tb.name not in seen:
                    seen.append(tb.name)
        except Exception:
            pass
    return seen


def _fresh_data():
    """Every question is answered from the database as it is now (field-app edits included): drop short-lived caches."""
    from . import graph
    net._cache.clear()
    net._names.cache_clear()
    graph.invalidate()


def answer(message: str, session_id: str | None = None, user: dict | None = None):
    from . import auth, commands
    user = user or dict(auth.ANON)
    sid, session = get_session(session_id)
    message = (message or "").strip()[:1000]
    lang = detect_language(message)
    db.start_trace()
    out = {}
    mode = "rules"

    if SQL_REQUEST.search(message) and session["last_sql"] and not SENSITIVE.search(message):
        sql = session["last_sql"]
        text = ("The SQL behind my previous answer:\n\n" + "\n\n".join(f"```sql\n{s}\n```" for s in sql) +
                "\n\nTables used: " + ", ".join(_tables_of(sql)))
        return {"session_id": sid, "language": lang, "mode": "info", "evidence": specialists.evidence("Query history", "Previous answer", ["Replayed stored SQL"]), "answer": text, "table": None, "diagram": None, "map": None,
                "sql": sql, "tables": _tables_of(sql)}

    if SENSITIVE.search(message):
        return {"session_id": sid, "language": lang, "mode": "refused", "evidence": specialists.evidence("Privacy check", "Access policy", ["Sensitive topic blocked"]), "table": None, "diagram": None, "map": None, "sql": [], "tables": [],
                "answer": "I can't help with that: user accounts, passwords, OTPs, login sessions, tokens and personal contact details are "
                          "deliberately blocked. I only answer questions about the electrical network (substations, feeders, DTCs, poles, connections)."}

    fixes = []
    direct = specialists.calculate(message) or specialists.knowledge(message, lang)
    if direct:
        text, out["evidence"] = direct
        mode = "specialist"
    else:
        try:
            _fresh_data()
            text = orchestrator.handle(message, session, user, out, find_scope)
            if text is not None:
                mode = "agents"
            if text is None:
                text = asset_reports.answer(message, session, out, find_scope)
            if text is None:
                text = pole_conditions.direct_links(message, session, out, find_scope)
            if text is None:
                text = pole_conditions.image_answer(message, session, out, find_scope)
            if text is None:
                text = pole_conditions.answer(message, session, out, find_scope)
            if text is None:
                text = dq_chat.answer(message, session, out, find_scope)
            if text is None:
                text = substation_chat.answer(message, session, out)
            else:
                session.pop("station_profile", None)
            if text is None:
                session.pop("station_profile", None)
                text = specialists.report(message, out)
            if text is not None:
                mode = mode if mode == "agents" else "report"
            else:
                message, fixes = spelling.correct(message)
                text = commands.handle(message, session, user, out)
                if text is not None:
                    mode = "command"
        except Exception:
            log.exception("network tool error")
            out.clear()
            mode = "unavailable"
            text = ("The network tool could not complete the request. Check database availability. "
                    "If you submitted a change, check its history before retrying. Electrical concepts and calculations are still available.")
    if text is None and config.LLM_ENABLED:
        try:
            text = llm_answer(message, session, out)
            mode = "llm"
        except Exception as e:
            log.warning("LLM path failed (%s: %s) - using rule engine", type(e).__name__, str(e)[:200])
            out.clear()
            db.start_trace()
            mode = "rules (llm unavailable)"
    if text is None:
        try:
            text = rule_answer(message, lang, session, out)
        except Exception as e:
            log.exception("rule engine error")
            mode = "unavailable"
            out.clear()
            text = "I couldn't retrieve the requested network records. Please check the database connection and the asset name."
    if text is None and config.LLM_PROVIDER == "ollama" and local_llm.available():
        prefer = out.pop("prefer_llm", False)
        no_ctx = out.pop("llm_no_ctx", False)
        try:
            text = local_sql_answer(message, session, out, strict=prefer, use_ctx=False if no_ctx else None)
            note = out.pop("note", "")
            text = text + note if text and note else text
            mode = f"local LLM ({config.OLLAMA_MODEL}) → SQL"
        except Exception as e:
            log.warning("local LLM failed: %s: %s", type(e).__name__, str(e)[:200])
            text = None if prefer else ("The local language model did not respond in time, and the rule engine has no matching question type. "
                                        "Try naming a substation, feeder, DTC or pole, e.g. \"HT poles of 11KV CHETNA feeder\".")
        if text is None and prefer:
            out.clear()
            text = _unsupported_filter(out)
            mode = "rules"
    if mode.startswith("local LLM") and not out.get("generic_sql"):
        out["evidence"] = specialists.evidence("Network queries", "No verified result",
            [f"No usable query from {config.OLLAMA_MODEL}"], ["Electrical concepts", "Show pole condition breakdown"])
    if text is None:
        mode = "clarify"
        text = ("I couldn't match that question to a network query or an electrical reference. "
                "Include an asset name, a field and a condition, or ask for **electrical concepts**.")

    if fixes:
        text = "_(read as: " + ", ".join(f"{a} → {b}" for a, b in fixes) + ")_\n\n" + text
    trace = [s for s in db.get_trace() if "information_schema" not in s and "pg_class" not in s]
    if out.get("generic_sql"):
        trace.append(out["generic_sql"])
    seen = []
    for s in trace:
        if s not in seen:
            seen.append(s)
    session["last_sql"] = seen[-6:]
    session["history"] += [{"role": "user", "content": message}, {"role": "assistant", "content": text}]
    session["history"] = session["history"][-12:]
    if "evidence" not in out:
        label = {"command": "Network operations", "clarify": "Guide", "unavailable": "Network tools"}.get(mode, "Network queries")
        source = "No verified result" if mode in ("clarify", "unavailable") else (
            "PostgreSQL query trace" if seen else "Application rules and session context")
        steps = [mode]
        if fixes:
            steps.append("Applied spelling corrections")
        if out.get("pending"):
            steps.append("Preview only")
        if out.get("refresh"):
            steps.append("Change recorded")
        if len(seen) > 6:
            steps.append("Showing the last six distinct SQL statements")
        out["evidence"] = specialists.evidence(label, source, steps,
            ["Electrical concepts", "Show pole condition breakdown"] if mode in ("clarify", "unavailable") else [])
    steps = out.get("agents") or [{"agent": orchestrator.attribute(message, out, mode), "action": mode,
                                   "status": "failed" if mode == "unavailable" else "ok"}]
    agent_memory.record({"message": message[:200], "session": sid[:8], "queries": len(db.get_trace()), "files": out.get("files"),
                         "issues": sum(s.get("issues", 0) for s in steps),
                         "steps": [{"agent": s["agent"], "action": s["action"], "status": s["status"], "ms": s.get("duration_ms")} for s in steps]})
    return {"session_id": sid, "agents": out.get("agents"), "files": out.get("files"), "language": lang, "mode": mode, "evidence": out["evidence"], "answer": text, "table": out.get("table"),
            "diagram": out.get("diagram"), "map": out.get("map"), "hierarchy": out.get("hierarchy"), "sql": seen[-6:], "tables": _tables_of(seen[-6:]),
            "change": out.get("change"), "saved_txn": out.get("saved_txn"), "resolved_preview": out.get("resolved_preview"),
            "pending": out.get("pending"), "refresh": out.get("refresh", False), "user": {k: user.get(k) for k in ("username", "role", "authenticated")},
            "context": {k: v for k, v in session["ctx"].items() if k in ("substation", "feeder", "dtc")}}
