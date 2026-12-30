"""
Local text-to-SQL through Ollama (runs on this machine, no internet).

The model only WRITES a query. The query is validated by sqlguard, executed read-only, and the answer the user
sees is built from the returned rows by our code - the model never states numbers itself, so it cannot invent them.
"""
import logging
import re
import time

import httpx
from cachetools import TTLCache, cached

from . import config, db

log = logging.getLogger("msedcl.local_llm")

RULES = """You translate questions about the MSEDCL electricity distribution network into ONE PostgreSQL SELECT query.
Output ONLY the SQL. No explanation, no markdown. Output exactly NO_SQL only if the question is not about the electricity network
(e.g. people, users, passwords, weather).

Hierarchy: sub_stations -> feeders -> HT poles -> DTCs (distribution_transformer_master) -> LT poles.
Key facts (follow exactly):
- feeders.sub_station_id -> sub_stations.id ; distribution_transformer_master.feeder_id -> feeders.id and .sub_station_id -> sub_stations.id
- A pole is pole_asset. Its location in the network comes from its site: pole_asset.site_id -> sites.id, then
  sites.substation_id, sites.feeder_id, sites.dtc_id (-> distribution_transformer_master.id). pole_asset has NO feeder/dtc columns you may use.
- HT pole: pole_asset.pole_category = 'HT Pole'; LT pole: 'LT Pole'; both: 'HT and LT Pole'.
- Coordinates: assets.latitude, assets.longitude where assets.id = pole_asset.asset_id (also for transformers and substations).
- Connections: asset_connections(from_asset_id, to_asset_id -> assets.id). Live only when "isDelete" IS NOT TRUE.
- Deleted rows: sub_stations/feeders/distribution_transformer_master use is_delete = 0 for live rows (integer).
  sites and assets use "isDelete" IS NOT TRUE (boolean, must be double-quoted). Always exclude deleted rows.
- Names: use ILIKE '%word%' for names typed by the user. DTC name column: dtc_name, code: dtc_code.
- Org hierarchy: regions, zones, circles, divisions, sub_divisions (bu_code); sub_stations has region_id, zone_id, circle_id, division_id, sub_division_id.
- Never query auth_user, login_otps, django_session, authtoken_token or other user/credential tables.
- A pole's feeder: COALESCE(m.feeder_id, s.feeder_id) with LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0.
- "how many" / "count" questions return count(*), not a list. Add LIMIT 200 to queries that list rows.
- Use only the columns listed below. When "Known entities" give an id, filter on that id.

- Never substitute one pole condition for another. Bend and bent refer to pole_condition = 'Bend'. Rusted is a different condition.
Examples:
Q: how many HT poles are there in total
SQL: SELECT count(*) AS ht_poles FROM pole_asset p JOIN sites s ON s.id = p.site_id JOIN assets a ON a.id = p.asset_id WHERE p.pole_category = 'HT Pole' AND s."isDelete" IS NOT TRUE AND a."isDelete" IS NOT TRUE
Q: which feeder has the most DTCs
SQL: SELECT f.name AS feeder, count(m.id) AS dtcs FROM feeders f JOIN distribution_transformer_master m ON m.feeder_id = f.id AND m.is_delete = 0 WHERE f.is_delete = 0 GROUP BY f.name ORDER BY dtcs DESC LIMIT 1
Q: list poles with condition Rusted under DTC MANTRI DP
SQL: SELECT p.nin, p.painted_pole_number, p.pole_category, p.pole_condition FROM pole_asset p JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0 WHERE m.dtc_name ILIKE '%MANTRI DP%' AND p.pole_condition ILIKE '%rusted%' LIMIT 200
Q: count rusted poles on the feeder   [Known entities: feeder '11KV SBH Colony' -> feeders.id = 7]
SQL: SELECT count(*) AS rusted_poles FROM pole_asset p JOIN sites s ON s.id = p.site_id AND s."isDelete" IS NOT TRUE JOIN assets a ON a.id = p.asset_id AND a."isDelete" IS NOT TRUE LEFT JOIN distribution_transformer_master m ON m.id = s.dtc_id AND m.is_delete = 0 WHERE COALESCE(m.feeder_id, s.feeder_id) = 7 AND p.pole_condition ILIKE '%rusted%'
Q: average pole height per pole category
SQL: SELECT p.pole_category, round(avg(p.pole_height), 2) AS avg_height_m, count(*) AS poles FROM pole_asset p JOIN sites s ON s.id = p.site_id WHERE s."isDelete" IS NOT TRUE GROUP BY p.pole_category ORDER BY poles DESC
"""

KEY_TABLES = ["sub_stations", "feeders", "distribution_transformer_master", "pole_asset", "sites", "assets", "asset_connections",
              "regions", "zones", "circles", "divisions", "sub_divisions", "lines", "feeder_pillar", "meter", "switch"]
_KEEP = re.compile(r"(^id$|_id$|name|code|nin|type|category|status|condition|voltage|capacity|height|latitude|longitude|is_delete|isDelete|"
                   r"phase|make|ownership|structure|material|number|district|rating|kva|year|date)", re.I)


@cached(TTLCache(maxsize=1, ttl=900))
def schema_block() -> str:
    """Compact live schema (key tables, useful columns only) - small enough for a 3B model on CPU."""
    cols = {}
    for t, c in db.query("""SELECT table_name, column_name FROM information_schema.columns
                            WHERE table_schema = 'public' AND table_name = ANY(:t) ORDER BY table_name, ordinal_position""",
                         {"t": KEY_TABLES}, limit=20000)[1]:
        cols.setdefault(t, []).append(c)
    lines = []
    for t in KEY_TABLES:
        if t in cols:
            keep = [c for c in cols[t] if _KEEP.search(c)][:28]
            lines.append(f"{t}({', '.join(c if c.islower() else f'{chr(34)}{c}{chr(34)}' for c in keep)})")
    return "Tables (selected columns):\n" + "\n".join(lines)


def system_prompt() -> str:
    return RULES + "\n" + schema_block()


_status = {"t": 0.0, "ok": False, "detail": ""}


def available(force: bool = False) -> bool:
    """Is Ollama running with the configured model? (cached 30 s)"""
    if config.LLM_PROVIDER != "ollama":
        return False
    if not force and time.time() - _status["t"] < 30:
        return _status["ok"]
    ok, detail = False, ""
    try:
        r = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=3)
        names = {m.get("name") for m in r.json().get("models", [])}
        ok = config.OLLAMA_MODEL in names or f"{config.OLLAMA_MODEL}:latest" in names
        detail = "ready" if ok else f"model {config.OLLAMA_MODEL} not installed (run: ollama pull {config.OLLAMA_MODEL})"
    except Exception as e:
        detail = f"Ollama not reachable at {config.OLLAMA_URL} ({type(e).__name__})"
    _status.update(t=time.time(), ok=ok, detail=detail)
    return ok


def status():
    available()
    return {"provider": config.LLM_PROVIDER, "model": config.OLLAMA_MODEL, "ready": _status["ok"], "detail": _status["detail"]}


def extract_sql(text: str) -> str | None:
    t = (text or "").strip()
    if not t or "NO_SQL" in t.upper()[:20]:
        return None
    m = re.search(r"```(?:sql)?\s*(.*?)```", t, re.S | re.I)
    if m:
        t = m.group(1)
    t = re.sub(r"^\s*SQL:\s*", "", t, flags=re.I)
    m = re.search(r"\b(WITH|SELECT)\b", t, re.I)
    if m:
        t = t[m.start():].strip()
    elif re.search(r"\bFROM\b", t, re.I):
        t = "SELECT " + t.strip()           # small models sometimes continue after "SQL:" and drop the leading SELECT
    else:
        return None
    t = t.split(";")[0].strip()
    return t or None


def generate_sql(question: str, context: str = "", previous_sql: str | None = None, error: str | None = None) -> str | None:
    """Ask the local model for one SELECT. Returns None when the model says the question is not answerable from the DB."""
    user = f"Q: {question}" + (f"   [Known entities: {context}]" if context else "") + "\nSQL:"
    msgs = [{"role": "system", "content": system_prompt()}, {"role": "user", "content": user}]
    if previous_sql and error:
        msgs += [{"role": "assistant", "content": previous_sql},
                 {"role": "user", "content": f"That query failed with: {error[:300]}\nWrite a corrected single SELECT. Output only SQL."}]
    r = httpx.post(f"{config.OLLAMA_URL}/api/chat", timeout=config.OLLAMA_TIMEOUT_S, json={
        "model": config.OLLAMA_MODEL, "messages": msgs, "stream": False, "keep_alive": "30m",
        "options": {"temperature": 0, "num_predict": 350, "num_ctx": 4096},
    })
    r.raise_for_status()
    return extract_sql(r.json().get("message", {}).get("content", ""))
