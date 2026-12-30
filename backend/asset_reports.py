"""Read-only reports on orphan poles, orphan image records and the images of one pole."""
import re

from . import config, db, network, specialists
from .pole_conditions import SCOPE, _scope

_VERB = r"(?:please )?(?:(?:show|list|find|get|check|identify|give|display|count|how many|number of|total)(?: me)? )?(?:(?:all|the) )*"
_TAIL = r"(?: are there| are)?(?: (?:in|on|of|under|for|from|at) (?:the )?(?P<scope>.+))?"
_PICTURE = r"(?:site )?(?:images?|photos?|pictures?)"
ORPHAN_POLES = re.compile(
    _VERB + r"(?:(?:(?P<k1>ht|lt) )?orphan(?:ed)? (?:(?P<k2>ht|lt) )?poles?"
    r"|(?:(?P<k3>ht|lt) )?poles? (?:(?:that|which) )?(?:are )?(?:not having|without|with no|having no|have no|with neither) "
    r"(?:any )?incoming (?:and|or|nor|&) (?:no )?outgoing(?: connections?)?)"
    r"(?P<nopic> (?:(?:that|which) (?:are |have )?)?(?:without|with no|missing|having no|no) " + _PICTURE + r")?" + _TAIL)
ORPHAN_IMAGES = re.compile(_VERB + r"(?:orphan(?:ed)?|unlinked) (?:pole )?" + _PICTURE + _TAIL)
POLE_IMAGES = re.compile(_VERB + _PICTURE + r" (?:of|for) (?:the )?pole (?:asset )?(?:id )?#?(?P<id>\d{1,12})")
_HAS_IMAGE = "EXISTS (SELECT 1 FROM site_images i WHERE i.site_id = s.id AND trim(i.image_file) <> '')"


def _resolve_scope(text, session, resolve):
    text = re.sub(r"(\d+)\s+kv\b", r"\1kv", text or "")
    if re.fullmatch(r"(?:whole|entire) network", text):
        text = ""
    # "33KV NAME" is how substations are written; try that reading first so a similarly named DTC does not win.
    if text.startswith("33kv ") and not re.search(r"\b(substation|feeder|dtc)\b", text):
        found = _scope(text + " substation", session["ctx"], resolve)
        if not found[2]:
            return found
    return _scope(text, session["ctx"], resolve)


def _remember(session, kind, entity):
    if entity:
        session["ctx"] = {kind: {"id": entity["id"], "name": entity["name"]}}


def _orphan_poles(m, session, out, resolve):
    kind, entity, error = _resolve_scope(m["scope"], session, resolve)
    if error:
        return error
    category = (m["k1"] or m["k2"] or m["k3"] or "").upper()
    params, where, name = {}, ['s."isDelete" IS NOT TRUE', 'a."isDelete" IS NOT TRUE', f"NOT {network.POLE_CONNECTED}"], "the whole network"
    if entity:
        params["id"] = entity["id"]
        where.append(SCOPE[kind] + " = :id")
        name = f"{entity['name']} {kind}"
    if category:
        params["category"] = category
        where.append(network.KIND + " = :category")
    if m["nopic"]:
        where.append("NOT " + _HAS_IMAGE)
    cols, rows, truncated = db.query(f"""
        SELECT a.id AS asset_id, p.nin, p.painted_pole_number AS pole_no, {network.KIND} AS kind, f.name AS feeder,
               CASE WHEN {_HAS_IMAGE} THEN 'Yes' ELSE 'No' END AS image, a.latitude::float8 AS lat, a.longitude::float8 AS lon,
               count(*) OVER () AS total, count(*) FILTER (WHERE NOT {_HAS_IMAGE}) OVER () AS unpictured
        FROM pole_asset p JOIN sites s ON s.id = p.site_id JOIN assets a ON a.id = p.asset_id
        LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0
        LEFT JOIN feeders f ON f.id = COALESCE(m.feeder_id, s.feeder_id) AND f.is_delete = 0
        WHERE {' AND '.join(where)} ORDER BY a.id""", params)
    total, unpictured = rows[0][-2:] if rows else (0, 0)
    _remember(session, kind, entity)
    out["evidence"] = specialists.evidence("Orphan poles", "PostgreSQL",
        ["No incoming or outgoing connection record",
         "Virtual poles use their physical parent's connections", "Excluded deleted sites and assets"], ["Show orphan poles without images", "Show orphan images"])
    what = f"orphan {category + '-only ' if category else ''}{'pole' if total == 1 else 'poles'}" + (" without a site image" if m["nopic"] else "")
    text = f"**{total:,} {what}** in {name}."
    if rows:
        out["table"] = dict(columns=cols[:-2], rows=[r[:-2] for r in rows], truncated=truncated)
        if not m["nopic"]:
            text += f"\n{unpictured:,} of them also have no site image."
        if truncated:
            text += f"\nShowing the first {len(rows):,}."
    return text


def _orphan_images(m, session, out, resolve):
    kind, entity, error = _resolve_scope(m["scope"], session, resolve)
    if error:
        return error
    params, where, name = {}, "TRUE", "the whole network"
    if entity:
        params["id"] = entity["id"]
        where = SCOPE[kind] + " = :id"
        name = f"{entity['name']} {kind}"
    cols, rows, truncated = db.query(f"""
        WITH images AS (
          SELECT i.id AS image_id, i.image_name, i.image_file, i.site_id,
                 CASE WHEN s.id IS NULL OR s."isDelete" IS TRUE THEN 'Site is deleted or missing'
                      WHEN NOT EXISTS (SELECT 1 FROM assets a WHERE a.site_id = s.id AND a."isDelete" IS NOT TRUE) THEN 'Site has no active asset'
                      WHEN NOT EXISTS (SELECT 1 FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
                                       WHERE p.site_id = s.id) THEN 'other' END AS reason
          FROM site_images i LEFT JOIN sites s ON s.id = i.site_id
          LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0
          WHERE {where}
        ), totals AS (
          SELECT count(*) AS checked,
                 count(*) FILTER (WHERE reason = 'Site is deleted or missing') AS dead,
                 count(*) FILTER (WHERE reason = 'Site has no active asset') AS empty,
                 count(*) FILTER (WHERE reason = 'other') AS other FROM images
        )
        SELECT x.image_id, x.image_name, x.image_file, x.site_id, x.reason, t.*
        FROM totals t LEFT JOIN images x ON x.reason <> 'other' ORDER BY x.reason, x.site_id, x.image_id""", params)
    checked, dead, empty, other = rows[0][-4:]
    orphans = dead + empty
    _remember(session, kind, entity)
    out["evidence"] = specialists.evidence("Orphan images", "PostgreSQL",
        ["Checked every site image record against its site and assets", "Image files on disk were not checked"],
        ["Show orphan poles without images"])
    text = (f"**{orphans:,} of {checked:,} image records** in {name} are orphaned.\n"
            f"• {dead:,} on a deleted or missing site\n• {empty:,} on a site with no active asset")
    if other:
        text += f"\nA further {other:,} belong to sites that have other assets but no pole. They are not counted as orphaned."
    if orphans:
        out["table"] = dict(columns=cols[:-4], rows=[r[:-4] for r in rows], truncated=truncated)
        if truncated:
            text += f"\nShowing the first {len(rows):,}."
    return text


def _pole_images(asset_id, out):
    cols, rows, truncated = db.query("""
        SELECT i.image_name, i.image_file, i.created_at::date::text AS added
        FROM pole_asset p JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE
        JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE
        LEFT JOIN site_images i ON i.site_id = s.id AND trim(i.image_file) <> ''
        WHERE a.id = :id ORDER BY i.id""", {"id": asset_id}, config.MAX_ROWS)
    out["evidence"] = specialists.evidence("Pole images", "PostgreSQL",
        ["Listed image records of the pole's site", "Image files on disk were not checked"])
    if not rows:
        return f"No active pole was found for asset {asset_id}."
    found = [r for r in rows if r[1]]
    if not found:
        return f"Pole asset {asset_id} has no site image recorded."
    out["table"] = dict(columns=cols, rows=found, truncated=truncated)
    return f"**{len(found)} image {'record' if len(found) == 1 else 'records'}** for pole asset {asset_id}. Poles sharing a site share its images."


def answer(message, session, out, resolve):
    q = " ".join(message.lower().strip(" ?.!\\").split())
    m = POLE_IMAGES.fullmatch(q)
    if m:
        return _pole_images(int(m["id"]), out)
    for pattern, report in ((ORPHAN_IMAGES, _orphan_images), (ORPHAN_POLES, _orphan_poles)):
        m = pattern.fullmatch(q)
        if m:
            return report(m, session, out, resolve)
    return None
