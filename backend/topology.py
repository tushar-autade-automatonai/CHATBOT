"""Directed wiring and parent-asset rules. Site assignment is separate from nesting."""
import re

DTC = {"DTC", "DISTRIBUTION_TRANSFORMER"}
LABELS = {
    "nested_dtc": "A DTC cannot be added as a child asset",
    "nested_pole": "A pole cannot be added as a child asset of a DTC",
    "ht_lt_poles": "No direct connection between HT and LT poles",
    "dtc_ht": "A DTC cannot feed an HT pole",
    "ht_lt_lines": "No direct connection between HT and LT busbars or lines",
}


def nesting(child, parent):
    if child in DTC:
        return "nested_dtc"
    if child == "POLE" and parent in DTC:
        return "nested_pole"


def band(node):
    code = node["type"] or ""
    if code.removeprefix("HT_").removeprefix("LT_") not in {
            "BUSBAR", "LINE", "LINE_FEEDER", "INCOMING_FEEDER", "CABLE"}:
        return None
    if code.startswith(("HT_", "LT_")):
        return code[:2]
    voltage = str(node.get("kv") or "").strip().upper()
    if voltage.startswith(("HT", "LT")):
        return voltage[:2]
    m = re.fullmatch(r"(\d*\.?\d+)\s*(KV|V)?", voltage)
    if m and float(m[1]) > 0:
        kv = float(m[1]) / (1000 if m[2] == "V" else 1)
        return "HT" if kv > 1 else "LT"


def connection(src, dst):
    if src["type"] in DTC and dst.get("kind") == "HT":
        return "dtc_ht"
    if {src.get("kind"), dst.get("kind")} == {"HT", "LT"}:
        return "ht_lt_poles"
    if {band(src), band(dst)} == {"HT", "LT"}:
        return "ht_lt_lines"


def violations(g, scope):
    for aid in sorted(scope):
        n = g.nodes[aid]
        parent = n.get("parent_asset_id")
        if parent in g.nodes:
            issue = nesting(n["type"], g.nodes[parent]["type"])
            if issue:
                yield issue, aid, f"Parent asset #{parent}"
    for cid, a, b, *_ in g.edges:
        if a not in scope and b not in scope:
            continue
        if g.nodes[a].get("site_deleted") or g.nodes[b].get("site_deleted"):
            continue
        issue = connection(g.nodes[a], g.nodes[b])
        if issue:
            yield issue, a if a in scope else b, f"Connection #{cid}: asset #{a} → #{b}"


def check_pair(g, source, target, relation):
    """Check recorded asset types, independent of the labels supplied by a caller."""
    if source not in g.nodes or target not in g.nodes:
        return "Both endpoints must be live assets."
    if source == target:
        return "Choose two different assets."
    a, b = g.nodes[source], g.nodes[target]
    if relation == "parent":
        issue = nesting(b["type"], a["type"])
    else:
        issue = connection(a, b)
    return LABELS.get(issue)


def command_error(text):
    """Explain prohibited creation requests before mapping or model fallback."""
    t = " ".join(text.lower().replace("→", " to ").replace("->", " to ").split())
    if re.search(r"\b(add|create|insert|attach|assign|map)\b", t):
        if re.search(r"\b(dtc|transformer)\b.*\bas (?:an? )?asset\b", t) and "pole" not in t:
            return LABELS["nested_dtc"]
        if re.search(r"\bpole\b", t) and re.search(r"\b(dtc|transformer)\b", t) and (
                re.search(r"\bas (?:an? )?(?:child )?asset\b", t) or re.search(r"\b(add|create|insert)\b", t)):
            return LABELS["nested_pole"]
    if not re.search(r"\b(connect|wire|link|join|add connection|make connection)\b", t):
        return None
    t = re.sub(r"\b(ht|lt) (to|and|with) (ht|lt) (poles?|lines?|busbars?)\b", r"\1 \4 \2 \3 \4", t)
    t = re.sub(r"\b(pole|line|busbar)s\b", r"\1", t)
    sides = re.findall(r"\b(?:(ht|lt)[ -]*(pole|bus[ -]?bar|line)|(?:dtc|transformer))\b", t)
    if len(sides) == 2:
        def node(side):
            level, typ = side
            if not typ:
                return {"type": "DTC"}
            if typ == "pole":
                return {"type": "POLE", "kind": level.upper()}
            return {"type": "LINE", "kv": level}
        a, b = map(node, sides)
        if " from " in t and " to " not in t:
            a, b = b, a
        return LABELS.get(connection(a, b))
