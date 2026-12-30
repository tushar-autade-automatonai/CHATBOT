"""Bounded chat specialists. Only the reporting tools below can access the database."""
import json
import math
import re

import httpx

from . import config, db, local_llm, network

# Each entry is also a retrieval document. Model output can select keys, never supply facts.
NOTES = {
    "Power factor": (
        r"power factor|pf|पॉवर फॅक्टर|पावर फॅक्टर",
        "Power factor is real power (kW) divided by apparent power (kVA). At the same voltage and real power, a lower factor requires more current, increasing resistive losses. For example, 80 kW at 100 kVA gives 0.8.",
        "पॉवर फॅक्टर = वास्तविक शक्ती (kW) ÷ आभासी शक्ती (kVA). उदा. 80 kW आणि 100 kVA यांचा पॉवर फॅक्टर 0.8 आहे."),
    "Power and energy": (
        r"power and energy|kw|kva|kwh|kvar|active power|reactive power|apparent power|real power|energy consumption",
        "kW measures real power. kVA measures apparent power. Reactive power (kvar) describes energy exchanged with electric and magnetic fields. kWh measures energy consumed over time. A constant 2 kW load uses 6 kWh in 3 hours.",
        "kW वास्तविक शक्ती, kVA आभासी शक्ती तर kWh वापरलेली ऊर्जा दर्शवते. 2 kW भार 3 तास चालल्यास 6 kWh ऊर्जा वापरली जाते."),
    "Transformer rating": (
        r"transformer rating|why (?:is a transformer|are transformers) rated in kva",
        "A transformer has voltage and current limits. Core losses depend mainly on voltage and frequency, while winding losses depend on current. The load determines power factor, so the rating uses kVA. At 100 kVA and a power factor of 0.8, real power is 80 kW.",
        "रोहित्राची क्षमता व्होल्टेज आणि प्रवाहावर अवलंबून असते. पॉवर फॅक्टर भारानुसार बदलतो, म्हणून क्षमता kVA मध्ये दर्शवतात."),
    "Transformer and DTC": (
        r"transformer and dtc|distribution transformer(?: cent(?:re|er))?|transformers?|dtcs?|डीटीसी|रोहित्र|ट्रान्सफॉर्मर",
        "A transformer uses magnetic induction to change AC voltage. A distribution transformer centre (DTC) supplies local LT circuits from a higher-voltage feeder. Its kVA rating describes capacity. Actual loading requires measurements.",
        "रोहित्र चुंबकीय प्रेरणेद्वारे एसी व्होल्टेज बदलते. डीटीसी उच्च दाबाच्या फीडरवरून स्थानिक कमी दाबाच्या वाहिन्यांना वीज पुरवते. kVA क्षमता आणि प्रत्यक्ष भार वेगळे आहेत."),
    "Feeder": (
        r"feeders?|फीडर",
        "A feeder carries power from a substation to downstream transformers or other loads. A feeder assignment in the database alone cannot establish a continuous physical connection. Check recorded links in the network trace.",
        "फीडर उपकेंद्रातून रोहित्रांपर्यंत किंवा इतर भारांपर्यंत वीज पोहोचवतो. प्रत्यक्ष जोडणी तपासण्यासाठी नोंदवलेल्या जोडण्या पहा."),
    "Substation": (
        r"(?:(?:electrical|power|distribution) )?sub[ -]?stations?(?: function| working)?|(?:purpose|function|role|working) of (?:an? )?substation|उपकेंद्र|विद्युत उपकेंद्र|उपकेंद्राचे कार्य",
        "A substation receives electricity, switches circuits and protects equipment. Many substations also change voltage. In a distribution substation, incoming power typically passes through a transformer to a busbar, which distributes power to outgoing feeders. A switching station can route power without changing voltage.",
        "उपकेंद्रात वीज स्वीकारली जाते, विद्युत परिपथांचे नियंत्रण आणि उपकरणांचे संरक्षण केले जाते. वितरण उपकेंद्रात रोहित्राद्वारे दाब कमी करून बसबार व फीडरमार्फत वीज पुढे पाठवली जाते."),
    "Substation equipment": (
        r"sub[ -]?station (?:equipment|components|parts|protection)|(?:main )?(?:equipment|components|parts) (?:of|in|used in) (?:a )?substation|inside a substation|उपकेंद्रातील उपकरणे",
        "A power transformer changes voltage. A busbar connects multiple circuits. A protection relay detects abnormal conditions and can signal a circuit breaker to interrupt a fault. Instrument transformers supply scaled measurements to meters and relays. A bay groups equipment for one circuit. Actual equipment varies by station.",
        "शक्ती रोहित्र विद्युतदाब बदलते. बसबार अनेक परिपथ जोडतो. संरक्षण रिले दोष ओळखून सर्किट ब्रेकरला परिपथ खंडित करण्याचा संकेत देते. एका परिपथाशी संबंधित उपकरणांच्या गटाला बे म्हणतात."),
    "Substation types": (
        r"sub[ -]?station types|(?:different )?types of (?:electrical )?sub[ -]?stations?|उपकेंद्राचे प्रकार",
        "A step-up substation raises voltage for transmission. A step-down substation lowers voltage for downstream networks. A distribution substation supplies local feeders. A switching station connects or separates circuits, often at one voltage level.",
        "स्टेप-अप उपकेंद्र दाब वाढवते, तर स्टेप-डाउन उपकेंद्र दाब कमी करते. वितरण उपकेंद्र स्थानिक फीडरना वीज पुरवते. स्विचिंग उपकेंद्र परिपथ जोडते किंवा वेगळे करते."),
    "Substation capacity": (
        r"substation capacity|mva|mva rating|capacity of a substation|उपकेंद्राची क्षमता",
        "MVA means megavolt-amperes, a unit of apparent power. Three transformers rated at 10 MVA each have a combined nameplate rating of 30 MVA. Available capacity depends on operating constraints. Actual demand requires measurements.",
        "MVA हे आभासी शक्तीचे एकक आहे. प्रत्येकी 10 MVA क्षमतेच्या तीन रोहित्रांची एकत्रित नाममात्र क्षमता 30 MVA आहे. प्रत्यक्ष भार मोजण्यासाठी मापन आवश्यक आहे."),
    "Substation voltage": (
        r"substation voltage|33\s*/\s*11\s*kv(?: substation)?|उपकेंद्राचा दाब",
        "In a 33/11 kV distribution substation, the nominal incoming voltage is 33 kV and the outgoing voltage is 11 kV. The nominal voltage ratio is 3 to 1. Distribution transformers farther along the feeders reduce voltage again for local loads.",
        "33/11 kV वितरण उपकेंद्रात येणारा नाममात्र विद्युतदाब 33 kV आणि बाहेर जाणारा 11 kV असतो. हे गुणोत्तर 3 ते 1 आहे."),
    "HT and LT": (
        r"ht|lt|high tension|low tension|एचटी|एलटी",
        "HT and LT mean high tension and low tension. In a distribution network, HT typically supplies transformers and LT serves local loads. A pole marked HT+LT carries both categories. Verify the actual voltage from the asset record.",
        "एचटी म्हणजे उच्च दाब आणि एलटी म्हणजे कमी दाब. HT+LT खांबावर दोन्ही प्रकारच्या वाहिन्या असतात."),
    "Ohm’s law": (
        r"ohm['’]?s? law|resistance|ओहमचा नियम",
        "For an ohmic resistor, voltage V = current I × resistance R. A 6 Ω resistance carrying 2 A has a 12 V drop. AC circuits with reactance also require impedance.",
        "ओहमचा नियम V = I × R. 6 Ω रोधातून 2 A प्रवाह वाहिल्यास 12 V दाबपात होतो."),
    "Line losses": (
        r"line loss(?:es)?|copper loss(?:es)?|i²r|i2r|voltage drop|technical losses",
        "Current through conductor resistance produces heat. Loss per conductor is I²R watts and the resistive voltage drop is IR volts. Doubling current quadruples the loss at constant resistance. AC voltage drop also depends on reactance and power factor.",
        "एका वाहकातील उष्णतेमुळे होणारी हानी I²R वॅट असते. रोध स्थिर असताना प्रवाह दुप्पट केल्यास हानी चौपट होते."),
    "Three-phase power": (
        r"(?:three|3)[ -]?phase(?: power)?|थ्री फेज",
        "For a balanced three-phase load, apparent power in VA is √3 × line-to-line RMS voltage × RMS line current. Multiply by power factor to get watts. Unbalanced loads require phase measurements.",
        "संतुलित थ्री फेज भारासाठी VA = √3 × दोन फेजमधील RMS व्होल्टेज × RMS लाइन प्रवाह. वॅट मिळवण्यासाठी पॉवर फॅक्टरने गुणा करा."),
    "Orphan pole": (
        r"orphan poles?|अनाथ खांब",
        "An orphan pole has zero incoming and zero outgoing connections. A single connection in either direction counts. Soft-deleted records are excluded. Missing data is one possible explanation. This label cannot establish whether equipment is energized.",
        "अनाथ खांबासाठी जिवंत नोंदींमध्ये जोडणी सापडत नाही. त्यावरून वीजपुरवठ्याची प्रत्यक्ष स्थिती ठरवता येत नाही."),
}


def evidence(agent, source, steps, suggestions=()):
    return dict(agent=agent, source=source, steps=steps, suggestions=list(suggestions))


def _semantic_topics(question):
    """Optional semantic retrieval for paraphrases. Only send a general question to local Ollama."""
    if config.LLM_PROVIDER != "ollama" or not local_llm.available():
        return []
    try:
        response = httpx.post(config.OLLAMA_URL + "/api/chat", timeout=min(config.OLLAMA_TIMEOUT_S, 12), json={
            "model": config.OLLAMA_MODEL, "stream": False, "format": "json",
            "options": {"temperature": 0, "num_predict": 75},
            "messages": [{"role": "system", "content": 'Select up to two electrical topics that answer the question. '
                          'Return JSON {"topics":[]} if unrelated or asking for actual network records. Exact keys only: '
                          + json.dumps(list(NOTES), ensure_ascii=False)},
                         {"role": "user", "content": question}]})
        response.raise_for_status()
        keys = json.loads(response.json()["message"]["content"])["topics"]
        if isinstance(keys, list):
            return list(dict.fromkeys(k for k in keys if isinstance(k, str) and k in NOTES))[:2]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return []


def knowledge(question, lang):
    q = question.lower().strip(" ?.!")
    if q in ("help", "what can you do", "electrical concepts", "मदत"):
        return ("Ask for a database report, a map, an electrical definition or a calculation. "
                "For network details include an asset name or code.\n\n**Electrical topics**\n" + " · ".join(NOTES),
                evidence("Guide", "Built-in topic index", ["Available tools and reference topics"],
                         ["What is a DTC?", "Calculate 100 kVA at PF 0.8", "Show pole condition breakdown"]))
    example = re.fullmatch(r"(?:what is |explain |how does )?(?:a )?33\s*/\s*11\s*kv(?: sub[ -]?station)?(?: work| mean)?", q)
    if example:
        q = "substation voltage"
    q = re.sub(r"^what (?:is|are) the (?:main )?(components|parts|types|purpose|function|role) of ", r"\1 of ", q)
    q = re.sub(r"^what equipment is used in a substation$", "substation equipment", q)
    q = re.sub(r"^what does a substation do$", "substation", q)
    # Keep asset and operational questions on the network path.
    if re.search(r"\d|\b(my|our|this|that|these|those|its|their|under|near|recorded|connected|show|list|count|move|update|set|delete)\b", q.replace("3-phase", "three-phase").replace("3 phase", "three phase").replace("i2r","i²r")):
        return
    prompt = re.match(r"^(?:please )?(?:what (?:is|are|does)|what['’]s|explain|define|describe|compare|difference between|how (?:does|do|is|are)|why (?:does|is|do)|tell me about|meaning of)\s+", q)
    topic = q[prompt.end():] if prompt else q
    topic = re.sub(r"^(?:an? |the )", "", topic)
    topic = re.sub(r"^(?:difference between|full form of) ", "", topic)
    if re.fullmatch(NOTES["Transformer rating"][0], q):
        topic = "transformer rating"
    topic = re.sub(r" (?:म्हणजे काय|काय आहे|समजावून सांगा|meaning|definition|stand for|full form|work|in simple terms|in electricity)$", "", topic)
    parts = re.split(r"\s+(?:and|vs\.?|versus|or)\s+|\s*/\s*", topic)
    keys = []
    for part in parts:
        key = next((k for k, (pattern, *_) in NOTES.items() if re.fullmatch(pattern, re.sub(r"^an? ", "", part))), None)
        if not key:
            keys = []
            break
        if key not in keys:
            keys.append(key)
    if not keys:
        keys = [k for k, (pattern, *_) in NOTES.items() if re.fullmatch(pattern, topic)]
    steps = ["Matched topic names"]
    if not keys and prompt and not re.search(r"\b(feeder|dtc|substation|pole|asset|in|of|at)\b", q) and re.search(
            r"power|electri|voltage|current|loss|transformer|resist|energy|phase|ohm|watts?", q):
        keys = _semantic_topics(question)
        steps = ["Ollama selected related topics from the index"]
        if not keys:
            keys = [k for k, (pattern, *_) in NOTES.items()
                    if re.search(rf"\b(?:{pattern})\b", topic)][:2]
            steps = ["Matched related terms in local notes"]
        if not keys:
            return ("I couldn't match this explanation to a reference topic. Try **Electrical concepts** for the index.",
                    evidence("Electrical reference", "No matching note", ["Checked the topic index"], ["Electrical concepts"]))
    if keys:
        text = "\n\n".join(f"**{k}**\n{NOTES[k][2 if lang == 'mr' else 1]}" for k in keys)
        suggestions = (["Show Pannalalnagar substation details", "What is a 33/11 kV substation?", "Explain substation equipment"]
                       if any(k.startswith("Substation") for k in keys) else ["Calculate 100 kVA at PF 0.8", "Electrical concepts"])
        return text, evidence("Electrical reference", "Built-in electrical notes", steps + keys,
                              [item for item in suggestions if item.lower().strip("?") != q])


def calculate(question):
    """Use only explicit positive quantities and reject leftover constraints."""
    q = question.lower().strip().rstrip(" ?.").replace("power factor", "pf")
    q = re.sub(r"(?<![\w.])([+-]?(?:\d+\.?\d*|\.\d+))\s*(%?)\s+pf\b", r"pf \1\2", q)
    if not re.search(r"\d", q) or not re.search(r"\b(?:calculate|convert|find|compute|what is|how many)\b|\d\s*(?:kva|kw)\b", q):
        return
    if re.search(r"\b(?:feeder|substation|dtc|pole|asset|transformer|recorded|my|our|this|that)\b", q):
        return
    values = {}
    def capture(match):
        num, unit, pf, percent = match.groups()
        unit = unit or "pf"
        if unit in values:
            values["duplicate"] = True
        values[unit] = float(num or pf) / (100 if percent else 1)
        return " "
    rest = re.sub(r"(?<![\w.])([+-]?(?:\d+\.?\d*|\.\d+))\s*(kva|kw|hours?|hrs?|h)\b|\bpf\s*(?:of|=|:)?\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*(%)?", capture, q)
    if not values or not ({"kw", "kva"} & values.keys()):
        return
    meta = evidence("Electrical calculator", "Values supplied in chat", ["Checked units and input range"],
                    ["Explain power factor", "What is kWh?"])
    rest = re.sub(r"\b(calculate|convert|compute|how many|what is|find|at|for|with|and|from|to|in|of|the|a|load|running|constant)\b|[,=]", " ", rest).strip()
    target = rest if rest in ("kw", "kva", "kwh", "energy", "pf") else ""
    if rest and not target:
        if re.search(r"\b(calculate|convert|compute)\b", q):
            return "I couldn't verify all units or conditions. Try **Calculate 100 kVA at PF 0.8** or **Calculate 5 kW for 3 hours**.", meta
        return
    if len(values) != 2 or any(not math.isfinite(v) or v <= 0 for v in values.values()) or values.get("pf", 1) > 1:
        return "Supply two positive values. Use a power factor above 0 and up to 1, or a percentage. Example: **100 kVA at PF 0.8**.", meta
    kw, kva, pf = (values.get(k) for k in ("kw", "kva", "pf"))
    hours = next((v for k,v in values.items() if k.startswith("h")), None)
    if kw and hours and target in ("", "kwh", "energy"):
        formula, result, unit = f"Constant load × time = {kw:g} kW × {hours:g} h", kw * hours, "kWh"
    elif kva and pf and target in ("", "kw"):
        formula, result, unit = f"kVA × PF = {kva:g} × {pf:g}", kva * pf, "kW"
    elif kw and pf and target in ("", "kva"):
        formula, result, unit = f"kW ÷ PF = {kw:g} ÷ {pf:g}", kw / pf, "kVA"
    elif kw and kva and kw <= kva and target in ("", "pf"):
        formula, result, unit = f"Power factor = {kw:g} kW ÷ {kva:g} kVA", kw / kva, ""
    else:
        return "Check the requested units. Real power in kW cannot exceed apparent power in kVA. For energy use kW and hours.", meta
    if not math.isfinite(result) or result <= 0:
        return "The result is outside the supported numeric range.", meta
    meta["steps"].append(formula)
    display = f"{result:,.8g} {unit}".rstrip()
    return f"**{display}**\n{formula}", meta


def report(question, out):
    """Exact reporting intents. Full matches prevent dropping extra conditions or scope."""
    q = " ".join(question.lower().strip(" ?.").split()).removeprefix("please ")
    breakdown = re.fullmatch(r"(?:show |give me )?(?:pole condition breakdown|poles by condition|pole condition report)", q)
    height = re.fullmatch(r"(?:count|how many) (?:(ht|lt) )?poles (?:are )?(?:taller than|higher than|over|above|with height (?:over|above|greater than)) (\d{1,6}(?:\.\d+)?)\s*(?:m|meters?|metres?)", q)
    feeders = re.fullmatch(r"(?:show|list|find|which) (?:all )?substations (?:(?:which|that) )?(?:have|with) (more than|at least|fewer than) (\d{1,6}) feeders?", q)
    params = {}
    if feeders:
        op = {"more than": ">", "at least": ">=", "fewer than": "<"}[feeders[1]]
        params["threshold"] = int(feeders[2])
        sql = f"""SELECT ss.id, ss.name AS substation, count(f.id) AS feeders
                  FROM sub_stations ss LEFT JOIN feeders f ON f.sub_station_id=ss.id AND f.is_delete=0
                  WHERE ss.is_delete=0 GROUP BY ss.id, ss.name HAVING count(f.id) {op} :threshold
                  ORDER BY feeders DESC, ss.id"""
        label = f"Substations with {feeders[1]} {feeders[2]} feeders"
    elif breakdown or height:
        base = (' FROM pole_asset p JOIN assets a ON a.id=p.asset_id JOIN sites s ON s.id=p.site_id'
                ' WHERE a."isDelete" IS NOT TRUE AND s."isDelete" IS NOT TRUE')
        if breakdown:
            sql = """SELECT COALESCE(NULLIF(trim(p.pole_condition), ''), 'Unrecorded') AS condition,
                     count(*) AS poles""" + base + " GROUP BY 1 ORDER BY poles DESC, 1"
            label = "Pole conditions across the network, including unrecorded values"
        else:
            params["height"] = float(height[2])
            sql = "SELECT count(*) AS poles" + base + " AND p.pole_height > :height"
            if height[1]:
                params["kind"] = height[1].upper()
                sql += f" AND {network.KIND} = :kind"
            label = f"{height[1].upper() + '-only ' if height[1] else ''}poles taller than {height[2]} m across the network"
    else:
        return
    cols, rows, truncated = db.query(sql, params)
    out["table"] = dict(columns=cols, rows=rows, truncated=truncated)
    out["evidence"] = evidence("Network reports", "PostgreSQL", ["Excluded deleted assets or records", label],
                               ["What is a feeder?", "Explain HT and LT"])
    if height:
        return f"**{rows[0][0]:,}** {label}. Poles without recorded heights are excluded."
    if not rows:
        return f"{label} — no matching records."
    return f"**{label}**\nShowing {len(rows)} {'row' if len(rows) == 1 else 'rows'}." + (" Results capped at the row limit." if truncated else "")


def check_filter(sql, question, ctx_ids, scope_kind=None):
    """Reject common dropped constraints before executing a model-generated report."""
    import sqlglot
    from sqlglot import exp
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return "Invalid PostgreSQL query."
    predicates = [node.this for node in tree.find_all(exp.Where, exp.Having)]
    fields = {c.name.lower() for p in predicates for c in p.find_all(exp.Column)}
    if not fields - {"isdelete", "is_delete"} and not tree.find(exp.Having) and not tree.find(exp.Avg, exp.Max, exp.Min, exp.Sum):
        return "The requested condition or aggregate is missing."
    q = question.lower()
    conditions = " ".join(p.sql(dialect="postgres").lower() for p in predicates)
    from .pole_conditions import LABELS, WORD
    requested = {LABELS[word] for word in WORD.findall(q)}
    if requested:
        actual = set()
        for predicate in predicates:
            for comparison in predicate.find_all(exp.EQ, exp.ILike, exp.Like):
                if not any(c.name.lower() == "pole_condition" for c in comparison.this.find_all(exp.Column)):
                    continue
                value = comparison.expression
                if not isinstance(value, exp.Literal) or not value.is_string or comparison.find_ancestor(exp.Not, exp.Or):
                    return "Use a direct positive pole_condition filter."
                actual.add(LABELS.get(value.this.lower().strip("%")))
        if actual != requested:
            return "The pole_condition value differs from the requested condition."
    if ctx_ids:
        allowed = {"feeder": {"feeder_id"}, "dtc": {"dtc_id"}, "substation": {"sub_station_id", "substation_id"}}
        names = {"feeder": "feeders", "dtc": "distribution_transformer_master", "substation": "sub_stations"}
        aliases = {t.alias_or_name.lower() for t in tree.find_all(exp.Table) if t.name.lower() == names.get(scope_kind)}
        def is_scope(column):
            if scope_kind is None:
                return column.name.lower().endswith("id")
            return (column.name.lower() in allowed.get(scope_kind, set()) or
                    (column.name.lower() == "id" and column.table.lower() in aliases))

        if not any(isinstance(eq.expression, exp.Literal) and eq.expression.this in {str(i) for i in ctx_ids}
                   and any(is_scope(col) for col in eq.this.find_all(exp.Column))
                   for predicate in predicates for eq in predicate.find_all(exp.EQ)):
            return "Use the supplied entity ID in a filter."
    for pattern, required in [
        (r"\b(leaning|tilted)\b", r"lean_tilt_observed"),
        (r"\b(older|newer) than\b", r"date|year|installed|installation"),
        (r"\b(ht|lt) poles?\b", r"pole_category|voltage_level"),
    ]:
        if re.search(pattern, q) and not re.search(required, conditions):
            return "Missing condition for the requested attribute."
    for word, op in (("more than", ">"), ("greater than", ">"), ("at least", ">="), ("at most", "<="),
                     ("fewer than", "<"), ("less than", "<"), ("older than", None), ("newer than", None)):
        for number in re.findall(rf"\b{word} (\d+(?:\.\d+)?)\b", q):
            prefix = rf"(?<![<>=]){op}\s*" if op else ""
            if not re.search(prefix + rf"\b{re.escape(number)}\b", conditions):
                return "Missing comparison or threshold."
    return None
