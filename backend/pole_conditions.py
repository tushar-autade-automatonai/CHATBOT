"""Read-only pole reports. Resolve network scope separately from each filter."""
import re
from difflib import SequenceMatcher

from . import config, db, network, specialists

# Survey labels. A lean/tilt flag and a corrosion flag are separate attributes.
LABELS = {"bend": "Bend", "bent": "Bend", "rust": "Rusted", "rusted": "Rusted",
          "rusty": "Rusted", "good": "Good", "broken": "Broken", "damaged": "Damaged",
          "poor": "Poor", "bad": "Bad"}
WORD = re.compile(r"\b(?:" + "|".join(LABELS) + r")\b")
SCOPE = {"substation": "s.substation_id", "feeder": "COALESCE(m.feeder_id, s.feeder_id)", "dtc": "s.dtc_id"}
SCOPE_WORD = re.compile(r"\b(substation|feeder|dtc)\b")
EXAMPLE = "Try **Show bent poles in Pannalalnagar substation** or **Count rusted HT poles in this feeder**."


def _scope(text, ctx, resolve):
    if not text:
        return None, None, None
    text = re.sub(r"\bsub[ -]station\b", "substation", text)
    ref = re.fullmatch(r"(?:this|that|the same|selected|current) (substation|feeder|dtc)", text)
    if ref:
        kind = ref[1]
        if not ctx.get(kind):
            return None, None, f"Please specify the {kind} name or code first."
        return kind, ctx[kind], None
    # Do not allow extra filters to be discarded as part of an asset name.
    hints = SCOPE_WORD.findall(text)
    if len(hints) > 1 or re.search(r"\b(with|without|except|where|and|or|above|below|than|only|not)\b", text):
        return None, None, "Please specify one condition and one network scope. " + EXAMPLE
    kind, matches, ambiguous = resolve(text, {})
    if not matches or kind not in SCOPE or (hints and kind != hints[0]):
        return None, None, "I couldn't identify that network scope. Please give the exact name or code."
    if ambiguous or len(matches) != 1:
        return None, None, "Several records match. Please specify the code. " + ", ".join(
            f"{e['name']} ({e.get('code') or 'no code'})" for e in matches[:5])
    entity = matches[0]
    words = re.findall(r"[a-z0-9]+", SCOPE_WORD.sub("", text))
    known = re.findall(r"[a-z0-9]+", re.sub(r"(\d+)\s*kv", r"\1kv", entity["name"].lower()))
    if not words or not all(w == str(entity.get("code", "")).lower() or any(
            w == k or (len(w) >= 5 and not w[0].isdigit() and SequenceMatcher(None, w, k).ratio() >= .82)
            for k in known) for w in words):
        return None, None, "I couldn't verify the entire scope. Please give the exact name or code."
    return kind, entity, None


def answer(message, session, out, resolve):
    q = " ".join(message.lower().strip(" \\?.!").split())
    labels = WORD.findall(q)
    if not labels or not re.search(r"\bpoles?\b", q):
        return
    if re.search(r"\b(set|change|move|edit|update|mark|fix|replace|assign|delete|remove|undo|redo|correct)\b", q):
        return
    if len(labels) != 1 or re.search(r"\b(?:not|except|excluding|without|non)\b", q):
        return "I can check one positive pole condition at a time. " + EXAMPLE
    label = LABELS[labels[0]]
    q = re.sub(r"(\d+)\s+kv\b", r"\1kv", q)
    body = WORD.sub("@", q)
    body = re.sub(r"^(?:please )?(?:(?:show|give|tell|display|list|find|get|identify|count|how many|number of|total)(?: me)? )?(?:(?:all|the) )*", "", body)
    match = re.fullmatch(
        r"(?:(ht|lt) )?(?:@ (?:(ht|lt) )?poles?|poles? (?:that are |which are |are |with (?:pole )?condition |where pole_condition = )?@)"
        r"(?: are there| are)?(?: (?:in|from|of|under|on|at|for) (.+))?", body)
    if not match or (match[1] and match[2]):
        return "I couldn't verify all the conditions in this question. " + EXAMPLE
    category = (match[1] or match[2] or "").upper()
    kind, entity, error = _scope(match[3], session["ctx"], resolve)
    if error:
        return error
    params = {"condition": label.lower()}
    where = ["lower(trim(p.pole_condition)) = :condition"]
    scope = "whole network"
    if entity:
        params["scope_id"] = entity["id"]
        where.append(SCOPE[kind] + " = :scope_id")
        scope = f"{entity['name']} {kind}"
    if category:
        params["category"] = category
        where.append(network.KIND + " = :category")
    count_only = bool(re.search(r"\b(count|how many|number of|total)\b", q))
    projection = "count(*) AS total" if count_only else (
        f"p.nin, p.painted_pole_number AS pole_no, p.pole_condition, {network.KIND} AS kind, "
        "f.name AS feeder, count(*) OVER () AS total")
    tail = "" if count_only else "ORDER BY p.nin, p.id LIMIT :fetch"
    if not count_only:
        params["fetch"] = config.MAX_ROWS + 1
    cols, rows, truncated = db.query(f"""
        SELECT {projection}
        FROM pole_asset p
        JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE
        JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
        LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0
        LEFT JOIN feeders f ON f.id = COALESCE(m.feeder_id, s.feeder_id) AND f.is_delete = 0
        WHERE {' AND '.join(where)} {tail}""", params)
    total = rows[0][-1] if rows else 0
    if entity:
        session["ctx"] = {kind: {"id": entity["id"], "name": entity["name"]}}
    if not count_only and rows:
        out["table"] = dict(columns=cols[:-1], rows=[r[:-1] for r in rows], truncated=truncated)
    filters = [("Condition", label), ("Scope", scope)]
    if category:
        filters.append(("Category", category + " only"))
    out["evidence"] = specialists.evidence("Pole conditions", "PostgreSQL",
        ["Exact match on pole_condition", "Excluded deleted sites and assets", f"{total:,} matching records"])
    out["evidence"]["filters"] = filters
    result = f"**{total:,} {'pole' if total == 1 else 'poles'}** with condition **{label}** · {scope}"
    if category:
        result += f" · {category} only"
    if truncated:
        result += f"\nShowing the first {len(rows):,} matches. Exports contain the displayed results only."
    return result


def image_answer(message, session, out, resolve):
    q = " ".join(message.lower().strip(" ?.！!.").split())
    m = re.fullmatch(
        r"(?:please )?(?:(?:how many|count|show|list|find|give|number of)(?: me)? )?(?:all )?"
        r"(?:(ht|lt) )?poles? (?:(?:that|which) )?(?:are )?"
        r"(?:not having|without|missing|with no|have no|having no|do not have|don't have|lack|lacking) "
        r"(?:(?:any|a|an) )?(?:site )?(?:images?|photos?|pictures?)"
        r"(?: (?:in|on|of|under|from|for) (.+))?", q)
    if not m:
        return None
    kind, entity, error = _scope(m[2], session["ctx"], resolve)
    if error:
        return error
    where = ['s."isDelete" IS NOT TRUE', 'a."isDelete" IS NOT TRUE']
    params = {}
    scope = "whole network"
    if entity:
        params["id"] = entity["id"]
        where.append({"feeder": "((s.dtc_id IS NULL AND s.feeder_id = :id) OR m.feeder_id = :id)",
                      "dtc": "m.id = :id", "substation": "s.substation_id = :id"}[kind])
        scope = f"{entity['name']} {kind}"
    if m[1]:
        params["category"] = m[1].upper()
        where.append(network.KIND + " = :category")
        scope += " · " + params["category"] + " only"
    cols, rows, truncated = db.query(f"""
        WITH scoped AS (
          SELECT a.id AS asset_id, p.nin, p.pole_number, {network.KIND} AS kind,
                 EXISTS (SELECT 1 FROM site_images i WHERE i.site_id=s.id AND trim(i.image_file)<>'') AS pictured,
                 (coalesce(trim(p.pole_condition_photo),'')<>'' OR
                  coalesce(trim(p.drone_image_reference),'')<>'') AS other_reference
          FROM pole_asset p JOIN sites s ON s.id=p.site_id JOIN assets a ON a.id=p.asset_id
          LEFT JOIN distribution_transformer_master m ON m.id=s.dtc_id AND m.is_delete=0
          WHERE {' AND '.join(where)}
        ), totals AS (
          SELECT count(*) AS total, count(*) FILTER (WHERE NOT pictured) AS missing,
                 count(*) FILTER (WHERE NOT pictured AND NOT other_reference) AS no_reference FROM scoped
        )
        SELECT p.asset_id,p.nin,p.pole_number,p.kind,p.other_reference,t.*
        FROM totals t LEFT JOIN scoped p ON NOT p.pictured ORDER BY p.asset_id""", params)
    total, missing, none = rows[0][-3:]
    if entity:
        session["ctx"] = {kind: {"id": entity["id"], "name": entity["name"]}}
    if missing:
        out["table"] = dict(columns=cols[:-3], rows=[r[:-3] for r in rows], truncated=truncated)
    out["evidence"] = specialists.evidence("Pole images", "PostgreSQL",
        ["Checked nonblank site image files", "Checked pole condition photos and drone references"])
    return (f"**{missing:,} of {total:,} poles** in {scope} have no site image. "
            f"**{none:,}** have no recorded image of any kind, including condition photos and drone references.")


# Sequence IDs are full route identifiers. A painted number or a NIN suffix
# can repeat on many branches. Resolve only unambiguous full references.
_SEQUENCE = f"""
    WITH poles AS (
      SELECT a.id, coalesce(nullif(trim(p.nin), ''), a.nin) AS nin, {network.KIND} AS kind,
             f.id AS fid, f.name AS feeder, coalesce(f.sub_station_id, s.substation_id) AS sid,
             s.dtc_id AS did, nullif(trim(p.pole_number_id),'') AS seq,
             nullif(trim(p.previous_pole_id),'') AS prev_ref, nullif(trim(p.next_pole_id),'') AS next_ref
      FROM pole_asset p JOIN assets a ON a.id=p.asset_id AND a."isDelete" IS NOT TRUE
      JOIN sites s ON s.id=p.site_id AND s."isDelete" IS NOT TRUE
      LEFT JOIN distribution_transformer_master m ON m.id=s.dtc_id AND m.is_delete=0
      LEFT JOIN feeders f ON f.id=coalesce(m.feeder_id,s.feeder_id) AND f.is_delete=0
    ), unique_ids AS (
      SELECT seq, min(id) AS id FROM poles
      WHERE seq !~* '(^|/)(null|none|na|n/a)($|/)' AND seq !~ '/$'
      GROUP BY seq HAVING count(DISTINCT id)=1
    ), steps AS (
      SELECT u.id AS prior, p.id AS following FROM poles p
      JOIN unique_ids u ON u.seq=p.prev_ref AND u.id<>p.id
      UNION
      SELECT p.id, u.id FROM poles p
      JOIN unique_ids u ON u.seq=p.next_ref AND u.id<>p.id
    ), neighbours AS (
      SELECT prior AS src, following AS dst, 'Next' AS position FROM steps
      UNION ALL SELECT following, prior, 'Previous' FROM steps
    )
"""


def _sequence_evidence():
    return specialists.evidence("Previous and next poles", "PostgreSQL",
        ["Matched previous_pole_id and next_pole_id to unique live pole_number_id values",
         "Checked references from both poles and retained branches",
         "Excluded self-references, placeholder IDs and ambiguous matches"])


def _neighbours(asset_id, out, position=None):
    _, rows, truncated = db.query(_SEQUENCE + """
        SELECT x.nin, n.position, y.kind, y.nin, y.id, y.feeder
        FROM poles x LEFT JOIN neighbours n ON n.src=x.id
        LEFT JOIN poles y ON y.id=n.dst
        WHERE x.id=:id ORDER BY n.position DESC, y.id""", {"id": asset_id})
    out["evidence"] = _sequence_evidence()
    if not rows:
        return f"No live pole with an active site was found for asset {asset_id}."
    lines = [f"**{rows[0][0] or 'Pole'}** (asset {asset_id})"]
    positions = [position] if position else ["Previous", "Next"]
    matches = [r[1:] for r in rows if r[1] in positions]
    for side in positions:
        labels = [f"{kind} {nin or 'pole'} (asset {aid})" for pos, kind, nin, aid, _ in matches if pos == side]
        lines.append(f"**{side}** — " + (", ".join(labels) or "No verified reference"))
    if matches:
        out["table"] = dict(columns=["Position", "Type", "NIN", "Asset ID", "Feeder"], rows=matches, truncated=truncated)
    return "\n".join(lines)


_DIRECT_PAIR = re.compile(
    r"(?P<first>ht|lt)(?: poles?)? "
    r"(?:(?:that |which )?(?:is |are )?(?:directly )?(?:connected|linked|wired|joined)"
    r"(?: directly)? (?:to|with)|(?:has |have |with )?(?:a )?(?:direct )?(?:connection|link)s? (?:to|with)|"
    r"(?:to|and|↔|→|->|-))"
    r" (?:an? |the )?(?P<second>ht|lt)\b(?: poles?)?"
    r"(?: (?:directly )?(?:pole )?(?:connections?|links?|connected|linked))?"
)
_LINK_EXAMPLE = "Try **Which HT poles are directly connected to LT poles in SBH Colony feeder?**"


def direct_links(message, session, out, resolve):
    q = " ".join(message.lower().strip(" .?!\\").split())
    lookup = re.fullmatch(
        r"(?:(?:show|find|list|what is|what are|which is|which are)(?: me)? )?(?:the )?"
        r"(previous|next|previous and next|next and previous|directly connected)(?: poles?)?"
        r" (?:of|for|to) (?:pole )?asset (?:id )?#?(\d+)", q)
    if lookup:
        side = lookup[1].title() if lookup[1] in ("previous", "next") else None
        return _neighbours(int(lookup[2]), out, side)
    q = re.sub(r"\b(ht|lt)-to-(ht|lt)\b", r"\1 to \2", q)
    q = re.sub(r"\b(ht|lt)\s*(↔|→|->|-)\s*(ht|lt)\b", r"\1 \2 \3", q)
    if not (re.search(r"\bht\b", q) and re.search(r"\blt\b", q)
            and re.search(r"\b(?:connected|connections?|linked|links?|wired|joined)\b", q)):
        return
    if re.search(r"\b(?:add|create|delete|remove|change|move|connect|wire|busbars?|lines?|cables?|transformers?)\b", q) or q.startswith("link "):
        return
    # Keep other intents such as "HT and LT poles connected to DTC X".
    if re.search(r"\b(?:ht and lt|lt and ht) poles? (?:are )?connected to\b", q):
        return
    if not re.search(r"\bpoles?\b|\bdirect(?:ly)?\b|\b(?:ht|lt) (?:to|↔|→|->|-) (?:ht|lt)\b", q):
        return
    body = re.sub(r"^(?:please )?(?:(?:which|what|show|list|find|identify|give|count|how many|number of|are there)(?: me)? )?"
                  r"(?:(?:all|the|any|direct|invalid|illegal|wrong|connections?|links?|between) )*", "", q)
    match = _DIRECT_PAIR.match(body)
    if not match or match["first"] == match["second"]:
        return "I couldn't verify the requested connection filter. " + _LINK_EXAMPLE
    scope = body[match.end():].strip()
    if scope:
        part = re.fullmatch(r"(?:in|under|on|of|at|for|across|from) (?:the )?(.+)", scope)
        if not part:
            return "I couldn't verify the extra filters. " + _LINK_EXAMPLE
        scope = part[1]
    scope = re.sub(r"(\d+)\s+kv\b", r"\1kv", scope)
    if re.fullmatch(r"(?:(?:all|every) (?:sub[ -]?stations?|feeders?)|(?:whole|entire) network)", scope):
        scope = ""
    parent = None
    nested = re.fullmatch(r"(.+? feeder) (?:in|under|of) (.+? sub[ -]?station)", scope)
    if nested:
        scope = nested[1]
        _, parent, error = _scope(nested[2], session["ctx"], resolve)
        if error:
            return error
    kind, entity, error = _scope(scope, session["ctx"], resolve)
    if error:
        out["evidence"] = specialists.evidence("Direct pole connections", "Scope unresolved", [error])
        return error
    if parent and db.scalar("SELECT sub_station_id FROM feeders WHERE id = :id AND is_delete = 0",
                            {"id": entity["id"]}) != parent["id"]:
        return f"I couldn't verify that **{entity['name']}** belongs to **{parent['name']}**. Please check the feeder code."
    first = match["first"].upper()
    second = match["second"].upper()
    params = {"first": first, "second": second}
    name, where = "the whole network", "TRUE"
    if entity:
        name = f"{entity['name']} {kind}"
        params["scope_id"] = entity["id"]
        where = {"feeder": "x.fid = :scope_id", "substation": "x.sid = :scope_id", "dtc": "x.did = :scope_id"}[kind]
    _, rows, truncated = db.query(_SEQUENCE + f""", scoped AS (
          SELECT x.* FROM poles x WHERE x.kind=:first AND {where}
        ), links AS (
          SELECT n.src, n.dst, string_agg(n.position, ' / ' ORDER BY n.position DESC) AS relation
          FROM neighbours n JOIN scoped x ON x.id=n.src JOIN poles y ON y.id=n.dst
          WHERE y.kind=:second GROUP BY n.src,n.dst
        ), totals AS (
          SELECT count(*) AS pairs, count(DISTINCT src) AS matched,
                 (SELECT count(*) FROM scoped) AS checked,
                 (SELECT count(*) FROM scoped x WHERE NOT EXISTS
                     (SELECT 1 FROM steps s WHERE s.following=x.id)) AS missing_previous,
                 (SELECT count(*) FROM scoped x WHERE NOT EXISTS
                     (SELECT 1 FROM steps s WHERE s.prior=x.id)) AS missing_next
          FROM links
        )
        SELECT x.nin, x.id, y.nin, y.id, l.relation, x.feeder, y.feeder, ss.name, t.*
        FROM totals t LEFT JOIN links l ON TRUE
        LEFT JOIN scoped x ON x.id=l.src LEFT JOIN poles y ON y.id=l.dst
        LEFT JOIN sub_stations ss ON ss.id=x.sid AND ss.is_delete=0
        ORDER BY ss.name, x.feeder, x.id, y.id""", params)
    if entity:
        session["ctx"] = {kind: {"id": entity["id"], "name": entity["name"]}}
    if parent:
        session["ctx"]["substation"] = {"id": parent["id"], "name": parent["name"]}
    pairs, poles, checked, missing, no_next = rows[0][-5:]
    out["evidence"] = _sequence_evidence()
    out["evidence"]["filters"] = [("Scope", name), ("In scope", first + " only"), ("Previous or next", second + " only")]
    note = f"\n{missing:,} of {checked:,} {first} poles have no verified previous pole." if missing else ""
    if no_next:
        note += f"\n{no_next:,} of {checked:,} {first} poles have no verified next pole."
    if not pairs:
        return (f"No direct {first}–{second} sequence matches verified in **{name}**. "
                f"Checked the previous and next poles of **{checked:,} {first}-only poles**." + note)
    out["table"] = dict(columns=[f"{first} NIN", f"{first} asset ID", f"{second} NIN", f"{second} asset ID",
                                 f"{second} position", f"{first} feeder", f"{second} feeder", f"{first} substation"],
                        rows=[r[:-5] for r in rows], truncated=truncated)
    subject = f"1 {first} pole" if poles == 1 else f"{poles:,} {first} poles"
    result = f"**{subject}** in **{name}** with an {second} pole immediately before or after."
    if pairs == 1:
        a, aid, b, bid, relation = rows[0][:5]
        result += (f"\n{first} **{a or 'NIN unavailable'}** (asset {aid})"
                   f"\n{relation} — {second} **{b or 'NIN unavailable'}** (asset {bid}).")
    else:
        result += f" Found **{pairs:,} distinct pole pairs**."
    if truncated:
        result += f" Showing the first {len(rows):,} pairs."
    return result + note
