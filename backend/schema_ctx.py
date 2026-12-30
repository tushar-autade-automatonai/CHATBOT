"""Builds the schema description given to the LLM, from the LIVE database (never hardcoded column names)."""
import re
from cachetools import TTLCache, cached
from . import config, db

DOMAIN_NOTES = """
ELECTRICAL HIERARCHY (verified against this database's foreign keys and data):
  regions -> zones -> circles -> divisions -> sub_divisions (BU code = sub_divisions.bu_code) -> sub_stations
  sub_stations -> feeders           via feeders.sub_station_id
  feeders      -> DTCs              via distribution_transformer_master.feeder_id  (also .sub_station_id). A DTC = distribution transformer centre.
  DTC          -> poles             pole_asset.site_id -> sites.dtc_id = distribution_transformer_master.id
  Poles do NOT carry feeder/DTC/substation themselves (pole_asset.feeder_id and dtc_id are empty). Always go pole_asset -> sites
  (sites.substation_id, sites.feeder_id, sites.dtc_id, sites.line_id) to find a pole's substation / feeder / DTC.
  Org columns (circle_id, division_id, ...) exist directly on sub_stations, feeders, lines, distribution_transformer_master.
  assets = every physical asset (asset_type_code: POLE, DISTRIBUTION_TRANSFORMER, SUB_STATION, FEEDER_PILLAR, SWITCH, ...); assets.site_id -> sites.
  pole_asset.asset_id -> assets.id ; pole attributes (nin, painted_pole_number, pole_type, pole_condition, pole_height, voltage_level, pole_category) live in pole_asset.
  HT vs LT pole: pole_category = 'HT Pole' => HT, 'LT Pole' => LT, 'HT and LT Pole' => both. assets."isDelete" IS TRUE marks deleted assets: exclude them.
  Physical connectivity: asset_connections(from_asset_id, to_asset_id -> assets.id, connection_type, voltage_level, connection_status).
  Count a connection only when "isDelete" IS NOT TRUE.
  An ORPHAN pole = a pole with no incoming or outgoing connections (exclude soft-deleted rows).
  Soft deletes: sites."isDelete" (boolean), feeders/sub_stations/distribution_transformer_master/circles/... is_delete (integer, 0 = live). Exclude deleted rows.
  DTC names are NOT unique (same dtc_name/dtc_code can exist under different feeders): identify DTCs by id.
  Transformer asset of a DTC: assets.nin = distribution_transformer_master.nin AND assets.asset_type_code = 'DISTRIBUTION_TRANSFORMER'.
  Geometry: sites.geom and assets.geom are PostGIS geometry (SRID 4326); latitude/longitude numeric columns also exist.
""".strip()

CORE = ["regions", "zones", "circles", "divisions", "sub_divisions", "sub_stations", "feeders", "lines",
        "distribution_transformer_master", "distribution_transformer", "assets", "asset_type", "sites",
        "pole_asset", "asset_connections", "feeder_pillar", "switch", "circuit_breaker", "meter"]
PRIORITY = re.compile(r"(^id$|code|name|nin|_id$|type|status|condition|voltage|capacity|height|latitude|longitude|is_|isDelete|category|application|number|district|ownership)", re.I)


@cached(TTLCache(maxsize=1, ttl=600))
def all_tables():
    return sorted(r[0] for r in db.query("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'", limit=1000)[1])


@cached(TTLCache(maxsize=1, ttl=600))
def build() -> str:
    tabs = [t for t in all_tables() if t not in config.BLOCKED_TABLES]
    cols = {}
    for t, c, ty in db.query("SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name, ordinal_position", limit=100000)[1]:
        cols.setdefault(t, []).append((c, ty))
    fks = {}
    for t, c, rt, rc in db.query("""SELECT tc.table_name, kcu.column_name, ccu.table_name, ccu.column_name FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu USING (constraint_name, table_schema)
        JOIN information_schema.constraint_column_usage ccu USING (constraint_name, table_schema)
        WHERE tc.constraint_type='FOREIGN KEY' AND tc.table_schema='public'""", limit=100000)[1]:
        fks.setdefault(t, {})[c] = f"{rt}.{rc}"
    est = dict(db.query("SELECT relname, GREATEST(reltuples,0)::bigint FROM pg_class WHERE relkind='r' AND relnamespace='public'::regnamespace", limit=10000)[1])
    short = {"character varying": "text", "timestamp with time zone": "ts", "double precision": "float", "bigint": "int8", "integer": "int", "boolean": "bool", "numeric": "num", "USER-DEFINED": "geom"}
    out = [DOMAIN_NOTES, "", "CORE TABLES (columns: name:type, ->fk):"]
    for t in CORE:
        if t not in cols:
            continue
        cl = cols[t]
        keep = [x for x in cl if PRIORITY.search(x[0])][:45] if len(cl) > 45 else cl
        parts = []
        for c, ty in keep:
            fk = fks.get(t, {}).get(c)
            parts.append(f"{c}:{short.get(ty, ty)}" + (f"->{fk}" if fk else ""))
        more = f" (+{len(cl) - len(keep)} more columns)" if len(keep) < len(cl) else ""
        out.append(f"- {t} (~{est.get(t, 0)} rows): " + ", ".join(parts) + more)
    others = [t for t in tabs if t not in CORE]
    out.append("\nOTHER QUERYABLE TABLES (names only; inspect via the describe_table tool): " + ", ".join(others))
    out.append("\nFORBIDDEN (sensitive, queries are rejected): " + ", ".join(sorted(config.BLOCKED_TABLES)))
    return "\n".join(out)


def describe_table(name: str) -> str:
    name = (name or "").lower()
    if name in config.BLOCKED_TABLES or name not in all_tables():
        return f"Table '{name}' is not available."
    rows = db.query("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema='public' AND table_name=:t ORDER BY ordinal_position",
                    {"t": name}, limit=1000)[1]
    return f"{name}: " + ", ".join(f"{c}:{t}" for c, t in rows)
