# MSEDCL Electrical Network Data Assistant

FastAPI + PostgreSQL/PostGIS backend, React + React Flow frontend. Works on the imported database `msedcl_poles_v1` (restored from `DB-v1 1.sql` with `pg_restore`; the dump file and the older `msedcl_poles` database are untouched). Full table/column/FK mapping: [DB_MAPPING.md](DB_MAPPING.md) (regenerate with `venv/bin/python tools/gen_db_mapping.py`).

## Run
```bash
./run_assistant.sh              # builds the UI once, serves everything on http://localhost:8000
# dev mode with hot reload: venv/bin/uvicorn backend.main:app --port 8000   +   cd frontend && npm run dev   (http://localhost:5173)
venv/bin/python -m pytest -q tests
```
Config lives in `.env` (git-ignored): `DB_HOST/DB_PORT/DB_NAME`, `RO_USER` (+`RO_PASSWORD`), optional `ANTHROPIC_API_KEY`, `LLM_MODEL` (default `claude-opus-5-5`), `STATEMENT_TIMEOUT_MS`, `MAX_ROWS`.

## What the schema actually looks like (verified, not assumed)
`regions → zones → circles → divisions → sub_divisions (bu_code) → sub_stations → feeders → distribution_transformer_master (DTC) → poles`.
Poles do **not** carry feeder/DTC/substation columns. A pole reaches its DTC/feeder/substation through `sites` (`pole_asset.site_id → sites.dtc_id / feeder_id / substation_id`).
Physical wiring is `asset_connections(from_asset_id, to_asset_id)`; **orphan pole** = no live connection (`"isDelete" IS NOT TRUE`). HT/LT comes from `pole_asset.pole_category` (`HT Pole` / `LT Pole` / `HT and LT Pole`; anything else stays "unspecified" - never guessed). Deleted assets (`assets."isDelete"`) are excluded. The transformer asset of a DTC is matched on `nin`. Soft deletes: `sites."isDelete"`, `*.is_delete`.

## Maps, filters and reports
* **Map tab** (Leaflet + OpenStreetMap, canvas renderer): substation / feeder / DTC scope, marker colours per asset class, show/hide filters, click any marker for full asset info, Excel/PDF buttons. Coordinates are `assets.latitude/longitude` (`geom` is the same point). The substation point is the `SUB_STATION` asset whose `nin` equals `sub_stations.code`; a DTC's point is its transformer asset. **Feeders have no coordinates in the data**, so they appear in the selectors and diagram but never as invented map points.
* **Lines are drawn only from live `asset_connections` rows.** Poles without such a row get a red ring ("connection unknown"); nothing is ever joined by proximity. The stats box states how many poles/DTCs are plotted and how many connections exist but have an unlocated endpoint (not drawn).
* **Dashboard filters**: Region, Zone, Circle, Division, Subdivision, BU, Substation, Feeder (cascading; picking a level clears the ones below). API: `/api/filters`, `/api/dashboard?region=&zone=&...`, `/api/map?substation_id|feeder_id|dtc_id=`, `/api/report?format=xlsx|pdf&include_poles=true&<filters>`.
* **Reports**: Excel (Summary, Substations, Feeders, DTCs, optional full Poles sheet with NIN, pole number, type, lat/long, connection status) and PDF (first 300 rows per table). Figures come from the same queries as the dashboard.
* In chat: "show … on the map" opens the Map tab for the entity in context (e.g. the feeder from the previous question).

## Two answering modes
* **AI mode** (when `ANTHROPIC_API_KEY` or an `ant auth login` profile exists): Claude calls typed tools (entity lookup, substation overview/hierarchy, DTC poles, issues, trace, diagram, map, validated `run_sql`, `describe_table`) with the live schema in a cached system prompt. Numbers must come from tool results; an answer containing numbers with no tool call is discarded.
* **Rule engine** (always available, also the fallback if the API fails): deterministic intents over the same network functions, a Marathi keyword lexicon, and `nl2sql.py` for generic counting/grouping.
Follow-ups ("and its feeders?") use per-session context. "Show the SQL" lists every statement behind the last answer.

## Security model (defence in depth)
1. `sqlguard.py` (sqlglot): exactly one SELECT/WITH; no INSERT/UPDATE/DELETE/DDL/COPY/INTO/FOR UPDATE; no `pg_*`, `lo_*`, `dblink`, `set_config`...; only `public` tables; sensitive tables blocked (`auth_user`, `login_otps`, `django_session`, `authtoken_token`, ...).
2. Dedicated read-only role `msedcl_readonly` (SELECT only, not superuser).
3. Every query runs in a READ ONLY transaction with `statement_timeout` (default 8 s).
4. Hard row cap (`MAX_ROWS`, default 500) wrapped around user/LLM SQL.
5. The browser only talks to `/api/*`; credentials and the API key stay server-side; unhandled errors return a generic message.

## Known limits (please read)
* **LLM mode is untested against the live Claude API** in the build environment (no credentials): the tool loop was verified with a scripted fake client only. Rule mode, the REST API, the diagram, map and dashboard UI and 44 tests were verified against the real database.
* Marathi works for keywords and answers; place/asset **names must be typed in Latin** (the database stores Latin names; a Devanagari spelling such as "पन्नालालनगर" is not matched).
* Data in `msedcl_poles_v1`: 5,039 substations but only 3 with live feeders/DTCs/poles (Pannalalnagar 7 feeders / 205 DTCs / 2,689 poles; Pole Factory 3 / 86 / 1,050; Motibag 4 / 0 / 605 - its 78 DTCs are soft-deleted). Several substations share a name (e.g. three "Pole Factory"), so the assistant asks which one you mean. 21 + 15 DTCs lack a located transformer asset and are not plotted.
* "Connected to a DTC" has two meanings: **assigned** (site.dtc_id) and **physically connected** (path to the DTC's transformer through live connections). Answers and the diagram report both; the physical trace is capped (index-driven BFS) and says when it was truncated. A pole without a connection record is reported as *unknown connection*, not as disconnected.
* The map plots at most 8,000 poles per view (it says when truncated); choose a feeder or DTC for dense areas.
* Scale: queries are parameterised and index-driven, results cached 60 s, pole lists paginated. Spatial GiST indexes already exist on `assets.geom/path/boundary` and `sites.geom`; for crore-scale data add an index on `sites(feeder_id)` (not indexed today) and consider a materialised view of pole→substation/feeder/DTC, plus bounding-box queries (`ST_MakeEnvelope`) for viewport-based map loading. I did not change your database.
* Setup: `setup_db.py` still expects the older plain-SQL file; the new dump is restored with `pg_restore --no-owner --no-privileges -d msedcl_poles_v1 "DB-v1 1.sql"` and then `GRANT SELECT ... TO msedcl_readonly`.
* The old Flask app (`app.py`, `index.html`, `nl2sql.py` partly reused) is untouched.
