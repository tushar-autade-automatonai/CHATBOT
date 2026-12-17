# MSEDCL GIS Network Assistant

A chatbot, GIS map and hierarchy report for the MSEDCL distribution network. Everything runs on this Ubuntu machine: FastAPI with PostgreSQL/PostGIS (read-only), a React + Leaflet UI, and a local language model through Ollama. Once prepared, it needs **no internet connection**.

> The page at `index.html` in the project root and `app.py` belong to the **old** Flask app on port 5000. The current app runs at **http://127.0.0.1:8000**, started with `./startup.sh`.

## Run it

```bash
cp .env.example .env              # first time only: fill in DB_HOST/DB_PORT/DB_NAME/RO_USER/RO_PASSWORD
./startup.sh                      # http://127.0.0.1:8000  (builds the UI if needed, preloads the local model)
./startup.sh --dev                # backend auto-reload + Vite dev server on http://127.0.0.1:5173
venv/bin/python -m pytest -q tests   # 74 tests, run against the live database
```

`startup.sh` checks PostgreSQL and starts Ollama if it is installed but not running. It rebuilds `frontend/dist` whenever a source file is newer than the build, then serves the backend and UI together on port 8000.

## One-time offline preparation (needs internet once)

```bash
tools/prepare_offline.sh
```

This script does four things:
1. Downloads the Python wheels into `vendor/wheels`, so later installs need no network.
2. Installs the npm packages and builds the UI.
3. Runs `ollama pull qwen2.5:3b` to fetch the local model.
4. Runs `tools/download_offline_map.sh` to fetch the offline street map.

The steps can also be run separately. The map step uses the `pmtiles` tool to extract a regional piece of the Protomaps OpenStreetMap basemap into `data/tiles/basemap.pmtiles`:

```bash
tools/download_offline_map.sh                      # Maharashtra, street level (shows the size and asks first)
MAXZOOM=13 tools/download_offline_map.sh           # smaller file, less street detail
BBOX=75.2,19.7,75.5,20.0 tools/download_offline_map.sh   # one city only
```

The backend serves this file itself, and the browser draws it with `protomaps-leaflet`, so the map makes no internet requests at all. Map data is © OpenStreetMap contributors (ODbL); keep the attribution that is shown on the map.

The network layers come from the database, not from tiles. Without the street map they are drawn on a plain grid, which the **Base map** switch also offers.

Do not use `tile.openstreetmap.org` as a tile source. Its usage policy forbids caching tiles for offline use, and it answers such requests with 403 "Access blocked" images. If you have your own raster tile server, set `TILE_UPSTREAM_URL` and `TILE_ONLINE_FETCH=1`, or copy tiles into `data/tiles/raster/{z}/{x}/{y}.png` or `data/tiles/raster.mbtiles`.

## Database

The database is `msedcl_poles_v1`, restored from `DB-v1 1.sql`. It is the newest of the three local databases: `msedcl_poles` is older and `msedcl_gis` is empty. The app connects only as the read-only role `msedcl_readonly`.

The full table, column and foreign-key mapping is in [DB_MAPPING.md](DB_MAPPING.md); regenerate it with `venv/bin/python tools/gen_db_mapping.py`. For larger datasets, run `tools/recommended_indexes.sql` once as the database owner. It adds indexes on `sites(feeder_id)`, the asset and DTC NIN columns, and pole NIN and number lookups, and it revokes the read-only role's access to the credential tables.

## The hierarchy: Substation → Feeder → HT Pole → DTC → LT Pole

Every link below was checked against the data. Nothing is inferred from distance.

| Link | How it is established |
|---|---|
| Substation → Feeder | `feeders.sub_station_id` |
| Feeder → HT pole | HT and HT+LT poles (`pole_asset.pole_category`) whose site is on the feeder (`sites.feeder_id`) and not assigned to a DTC. These form the 11 kV line. |
| HT pole → DTC | A **live `asset_connections` record** between the HT pole and the DTC's transformer asset (matched on `assets.nin = distribution_transformer_master.nin`) |
| DTC → LT pole | LT and HT+LT poles assigned to the DTC through `pole_asset.site_id → sites.dtc_id` |

Every pole on a feeder falls into exactly one bucket: HT line, LT on a DTC, LT with no DTC recorded, or other. A test checks that the buckets add up to the feeder total.

A DTC with no recorded connection to an HT pole is shown as **not linked**. In 33KV PANNALALNAGAR, 188 of 205 DTCs are linked; in POLE FACTORY, 27 of 86.

The full hierarchy is available in several places:
- **GIS Map** tab: the hierarchy tree.
- **Hierarchy** tab: tables with paging.
- **Excel report**: four extra sheets (Feeders, DTCs, HT poles, LT poles).
- **Chat**: "Show the complete hierarchy of Pannalalnagar substation".
- **API**: `/api/hierarchy/substation/{id}`, `/api/hierarchy/feeder/{id}/ht-poles`, `/api/hierarchy/dtc/{id}/lt-poles`, `/api/pole?q=<NIN or pole number>`.

## GIS map

- **Overview:** all 4,947 located substations (92 have no coordinates). The large markers are the substations that have feeders, DTCs or poles.
- **Substation view:** one symbol per asset type:
  - substation: red square ⚡
  - DTC: purple triangle
  - HT pole: orange
  - HT+LT pole: yellow
  - LT pole: small green
  - HT lines: one colour per feeder; LT lines: green
  - Underground cables: dashed lines (pink = HT, cyan = LT), from `asset_connections.connection_type` "Underground" / "Underground Service Cable"; the popup shows the linked `cable` record (type, size, cores, insulation, length)
  - Feeder pillars, RMUs, switches and other equipment at the ends of those cables: cyan diamonds
  - poles with no connection record: an optional red ring
- **Controls:** zoom and pan, a scale bar, a coordinate readout, and layer checkboxes that also act as the legend, with counts. Feeders can be shown or hidden from the tree.
- **Search:** by substation, feeder, DTC, pole NIN or painted pole number.
- **Selection:** clicking an asset highlights it, opens a popup and fills the info card.
- **Hierarchy tree:** feeder → HT poles → DTCs fed by each pole → LT poles, loaded as you expand it. Clicking any item flies the map to it.
- **Chat links:** answers that include a map have an "Open in GIS map" button, which opens this view focused on the same asset.
- **Lines** are drawn only from live `asset_connections` records. Feeders have no coordinates of their own, so they appear as their recorded HT lines.

## Chatbot

Questions are answered in this order:

1. **Rule engine** (deterministic, under 1.5 s). It covers:
   - counts and summaries for a substation, feeder or DTC, and the full hierarchy;
   - the HT poles of a feeder, and which HT pole feeds a DTC;
   - the LT poles of a DTC, and pole details by NIN or number;
   - "which DTC or feeder has the most or fewest …", orphan and connection checks, maps and diagrams;
   - Marathi keywords.
2. **Local LLM** (Ollama, `qwen2.5:3b`, about 10–40 s on CPU). It handles questions the rules don't model, such as attribute filters and aggregates ("count rusted poles under 11KV CHETNA feeder", "average height of LT poles under MANTRI DP"). The model only *writes* a SELECT, using a compact live schema and the entities from the conversation:
   - `sqlguard` validates the query: a single SELECT, allowed tables only, credential tables blocked;
   - it runs read-only with a timeout and a row cap;
   - **the answer is built from the returned rows by code**, so the model cannot invent numbers;
   - if the query fails it retries once, then falls back to the rule engine with a note that the filter was not applied.
3. **Claude** (optional, cloud): only when `LLM_PROVIDER=anthropic` and an API key are set.

Every answer shows the SQL and tables it used. Follow-ups ("and how many HT poles does it have?") reuse the last substation, feeder or DTC. A message with nothing about the network ("what is the weather") is not answered with the previous entity. User and credential tables are never read: the nl2sql engine no longer maps "users", and its SQL passes through `sqlguard` too.

The 7B models do not fit in this machine's free RAM (8 GB total), so the default is `qwen2.5:3b`. Set `OLLAMA_MODEL` to use another model.

## Security

1. `sqlguard.py` parses every free-form query with sqlglot. It allows exactly one SELECT/WITH statement and no write, DDL, COPY or INTO. Functions such as `pg_*` and `dblink` are blocked, only `public` tables are allowed, and sensitive tables (`auth_user`, `login_otps`, `django_session`, `authtoken_token`, …) are refused.
2. All database access uses the read-only role, in READ ONLY transactions with `statement_timeout` (8 s by default), and free-form queries are capped at `MAX_ROWS`.
3. Credentials stay in `.env`, which is git-ignored. The browser only talks to `/api/*` and `/tiles/*`, and errors return a generic message.

## Performance

- Queries are parameterised and index-driven.
- Network results are cached for 60 s.
- Map payloads are gzip-compressed: a substation's map shrinks from about 1 MB to 110 KB.
- Pole lists are paginated (`page`, `page_size` up to 1,000).
- The map draws with Leaflet's canvas renderer and plots up to 8,000 poles per view.
- The local model stays loaded for 30 minutes after use, so follow-up questions skip the load time.

## Known limits

- **Data coverage:** only 6 substations have feeders, DTCs or poles. Many DTCs have no LT poles recorded; the app shows 0 rather than estimating.
- **Local model accuracy:** the 3B model is good at simple filters and aggregates but can still fail on complex joins. When it fails, the answer says so.
- **Names:** must be typed in Latin script; Marathi keywords work.

## Files

| Path | What |
|---|---|
| `backend/main.py` | API routes, tile serving and the built UI |
| `backend/hierarchy.py` | Substation → Feeder → HT pole → DTC → LT pole |
| `backend/geo.py` | Map payloads, substation layer, search |
| `backend/network.py` | Network counts, DTC detail, trace, issues, dashboard |
| `backend/assistant.py` | Chat orchestration (rules → local LLM → optional Claude) |
| `backend/local_llm.py` | Ollama text-to-SQL |
| `backend/sqlguard.py` | SQL validation |
| `backend/tiles.py` | Offline base maps |
| `frontend/src/GisMap.jsx` | GIS map tab |
| `frontend/src/HierarchyView.jsx` | Hierarchy tab |
| `startup.sh` | Start script |
| `tools/prepare_offline.sh` | One-time offline preparation |
| `tools/download_offline_map.sh` | Offline street map download |
| `tools/recommended_indexes.sql` | Admin-only indexes and REVOKE statements |
| `.env.example` | Configuration template |
