# MSEDCL GIS Network Assistant

A chatbot, GIS map and hierarchy report for the MSEDCL distribution network. Everything runs on this Ubuntu machine: FastAPI with PostgreSQL/PostGIS, a React + Leaflet UI with a MapLibre street map underneath, and a local language model through Ollama. Once prepared, it needs **no internet connection**.

Questions and analysis use a read-only database role. Changes to network data (moving a pole, correcting an attribute, remapping a DTC) go through a separate editor role, always as **preview → confirm**, and every confirmed change is logged and can be undone. See [Audited editing, undo and redo](#audited-editing-undo-and-redo) and [docs/API.md](docs/API.md).

> The page at `index.html` in the project root and `app.py` belong to the **old** Flask app on port 5000. The current app runs at **http://127.0.0.1:8000**, started with `./startup.sh`.

## Run it

```bash
cp .env.example .env              # first time only: fill in DB_HOST/DB_PORT/DB_NAME/RO_USER/RO_PASSWORD
tools/apply_migrations.sh         # first time only: audit schema + editor role (needs the postgres superuser once)
venv/bin/python -m tools.users add <name> --role admin     # first time only: prints a generated password
./startup.sh                      # http://127.0.0.1:8000  (builds the UI if needed, preloads the local model)
./startup.sh --dev                # backend auto-reload + Vite dev server on http://127.0.0.1:5173
venv/bin/python -m pytest -q tests   # 110 tests (see "Tests" below)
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

The steps can also be run separately. The map step is pure Python (no other tool to download). It reads only the needed tiles of the public Protomaps OpenStreetMap build with HTTP range requests:

```bash
tools/download_offline_map.sh                      # shows the size and asks first; YES=1 skips the question
YES=1 DETAIL_ZOOM=16 tools/download_offline_map.sh # more street detail
venv/bin/python -m tools.extract_basemap --detail-bbox 75.2,19.7,75.5,20.0   # add a street-level area
```

It does three things:
1. `data/tiles/basemap.pmtiles` (about 120 MB): all of Maharashtra up to zoom 12, plus street level (zoom 15: buildings, every road) around every substation that has network data. The areas are read from the database.
2. `data/tiles/assets/`: fonts and sprites, so map labels and icons also render offline.
3. Imports the buildings, roads, wooded/green areas and water of that map into `gis_ext.feature`, for the building, road and vegetation checks (needs the migration).

The backend serves all of it; the browser draws it with **MapLibre GL** underneath the network layers (dark or light style), so the map makes no internet requests at all. Map data is © OpenStreetMap contributors (ODbL); keep the attribution that is shown on the map.

The network layers come from the database, not from tiles. Without the street map they are drawn on a plain grid, which the **Base map** switch also offers.

Do not use `tile.openstreetmap.org` as a tile source. Its usage policy forbids caching tiles for offline use, and it answers such requests with 403 "Access blocked" images. If you have your own raster tile server, set `TILE_UPSTREAM_URL` and `TILE_ONLINE_FETCH=1`, or copy tiles into `data/tiles/raster/{z}/{x}/{y}.png` or `data/tiles/raster.mbtiles`.

## Database

The database is `msedcl_poles_v1`, restored from `DB-v1 1.sql`. It is the newest of the three local databases: `msedcl_poles` is older and `msedcl_gis` is empty. The app reads as the read-only role `msedcl_readonly`. Confirmed edits use a second role, `msedcl_editor`.

`migrations/001_gis_editing.sql` (applied by `tools/apply_migrations.sh`) is additive: it creates two new schemas and one role and never alters an existing table.
- **`gis_audit`**: `app_user`, `change_txn`, `change_item` (old/new values plus the complete original row), `txn_event` (apply/undo/redo, append-only) and `network_snapshot`.
- **`gis_ext`**: optional reference layers (`tree`, `feature`).
- **`msedcl_editor`**: may UPDATE only a whitelist of columns: coordinates, pole and DTC attributes, site/DTC feeder mapping, and the soft-delete flag of connections. It cannot change ids, asset NINs, `assets."isDelete"`, DTC `nin`/`dtc_code` (a trigger copies those to `assets`), or any other table, and it cannot DELETE anything.

`migrations/rollback/001_gis_editing_down.sql` removes it again.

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
- **Selection:** clicking a pole, DTC or piece of equipment opens the **asset panel**:
  - **Overview:** NIN, coordinates, substation/feeder/DTC mapping and incoming/outgoing connection counts, with buttons to highlight the connections (orange = outgoing, blue = incoming, in recorded direction), trace the path to the source and the assets downstream, and measure the distance to another asset (straight line and along the recorded network).
  - **Attributes:** every column of `pole_asset`, `distribution_transformer_master`, `assets` and `sites`.
  - **Connections:** the recorded connections; click one to jump to the other end.
  - **History:** the asset's changes, with Undo/Redo.
  - **Edit:** type new coordinates or **✥ Drag on map** and drop the yellow marker; change an attribute (existing values are offered); or remap a pole to another DTC or feeder, or a DTC to another feeder. Each of these shows a **preview** (current vs new value per field), and only **Confirm & save** writes. The map then redraws at once and shows the **before / after** positions with the distance moved.
- **Analysis overlay** (in the layer box, for the substation or the selected feeder), each with its own symbols and toggles:
  - **Connectivity:** cut points (poles with 2+ outgoing connections) sized by the assets downstream, bridge connections, endpoints, junctions, disconnected poles, sections with no recorded source, duplicate connection records, cross-feeder links.
  - **Attribute validation:** issues ringed by severity.
  - **Tree / vegetation**, **buildings & roads**, **span / GPS anomalies & correction suggestions**. Clicking a suggestion opens the asset with the suggested position filled in, still needing preview + confirm.
  - Every layer is labelled **DB** (a recorded fact) or **GIS** (a potential risk computed from geometry). GIS reports download as Excel.
- **Hierarchy tree:** feeder → HT poles → DTCs fed by each pole → LT poles, loaded as you expand it. Clicking any item flies the map to it.
- **Chat links:** answers that include a map have an "Open in GIS map" button, which opens this view focused on the same asset.
- **Lines** are drawn only from live `asset_connections` records. Feeders have no coordinates of their own, so they appear as their recorded HT lines.

## Chatbot

Questions are answered in this order:

0. **Commands** (deterministic): edits, undo/redo/history and network/GIS analysis. See [Chat commands](#chat-commands).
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

## Audited editing, undo and redo

**Flow (chat, map and API alike):**
1. **Plan.** The request is resolved to exact rows: a pole by asset id, exact NIN, pole number or `PL123`. NINs and pole numbers repeat in this database (hundreds of poles share NINs ending in `/PL/null`), so when more than one pole matches, **nothing is changed** and the candidates are listed by asset id.
2. **Preview.** It shows every field's current and new value and is never written. It is kept server-side for 15 minutes.
3. **Confirm** (Editor or Administrator). This is one transaction:
   - lock the rows;
   - check that every current value still equals what the preview showed (otherwise abort, "data changed since the preview");
   - snapshot the complete rows and the affected feeders' network;
   - UPDATE;
   - write the change id, user, role, source, request text, old/new values and the full original row;
   - commit.
   Bulk changes (10+ rows) also write the original rows to `data/backups/<time>_<change id>.json.gz`.
4. **Undo / Redo** restore the exact stored values of the whole change (all rows of a bulk change together). If a row was modified after the change, the undo is refused and the conflicting fields are listed; only an administrator can force it, and the force is recorded.
5. **History**: the **Changes & Undo** tab, the asset panel's History tab, chat ("show modification history for pole asset 68") and `/api/edit/history`. Before/after reports download as Excel or CSV.

**What a move changes:**
- `assets.latitude/longitude/geom`;
- the copy in `pole_asset.location_code_x/y` when it equals the old position;
- the site's position when the site holds only that asset (sites are unique per position);
- `updated_at` / `updated_by` (`gis:<user>`).

Moves outside the service area (`GPS_BBOX`) or longer than 20 km need an administrator. Swapped latitude/longitude is detected and refused.

**Roles:** anonymous users are **Viewers** (read, analyse, preview). **Editors** can confirm changes of up to 200 rows and undo/redo their own changes. **Administrators** have no row limit up to 5,000, can change identifiers (pole NIN), undo anyone's change and force conflicting undos. Manage users with `venv/bin/python -m tools.users add|passwd|role|disable|enable|list`. Accounts live in `gis_audit.app_user` (PBKDF2 hashes); logins return a signed token (`APP_SECRET`) that expires after `TOKEN_HOURS`.

## Connectivity analysis

Built only from live `asset_connections` records between live assets. Distance is never used to decide connectivity, and poles on deleted sites are not part of the network.
- **Source:** the substation equipment recorded in the same connected section (incoming feeder, busbar, power transformer, switchgear, circuit breaker); for a DTC scope, the transformer. A section with no recorded source is a **network break**. It is analysed from its best-connected HT asset, and the answer says so.
- **Cut points**: poles with **2 or more recorded outgoing connections** (where the line splits), with the number of assets downstream of each, **bridges**, **endpoints**, **junctions**, **disconnected** poles/DTCs, **duplicate** records for the same pair, poles wired to **other feeders**, assets with **no incoming** connection, and connections recorded **against the flow**. Cut points are checked against an independent count in the tests. On the map, analysis markers are shown only for feeders whose checkbox is ticked in the tree.
- **Trace:** the path from the source to any asset, and what loses supply if that asset fails.
- **DTC outgoing LT lines:** each recorded connection from the transformer to an LT-side asset starts a line, with its poles, end poles and length, alongside the DTC's own `number_of_lt_circuits` attribute.
- **Compare with the previous version:** every confirmed edit first stores a snapshot of the affected feeders. "Compare feeder X with the previous version" lists connections added or removed, assets added, removed or moved, and the edits made since. The first comparison stores a baseline.

## Attribute validation

All checks are read-only SQL over the live schema. Columns are looked up first, and a check whose column does not exist is reported as skipped.
- **Poles:** missing NIN, NIN without a pole-number part (`…/null`), duplicate NIN, missing or invalid GPS, the coordinate copy differing from the asset position, missing site/substation/feeder mapping, LT pole without a DTC, feeder of another substation, site feeder ≠ DTC feeder, deleted DTC, missing pole number, non-POLE asset type, no HT/LT category, voltage contradicting the category, non-standard voltage spelling, implausible height or health index, no connection to a live asset, duplicate connection records, cross-feeder wiring.
- **DTCs:** missing NIN, duplicate code in a substation, no feeder, feeder of another substation, no capacity, no transformer asset, no coordinates, no recorded HT feed.
- **Missing values** of key pole attributes.
- A **data-quality score** (0–100) per substation, feeder or DTC, and a feeder health report that combines validation with connectivity.

## GIS analysis

Findings are labelled **database** (recorded by the field survey, e.g. `pole_asset.tree_encroachment`) or **gis** (a *potential* risk computed from recorded positions and reference layers; needs a field check). Spans are straight lines between the two recorded asset positions.
- **Trees.** The database has no tree inventory. Reported instead:
  - poles flagged by the survey (279);
  - spans running through wooded/green areas of the offline map.
  Import a tree inventory to get line-to-tree clearances (HT 3 m and LT 1.5 m by default, configurable per request):
  ```bash
  venv/bin/python -m tools.import_gis_layer trees trees.csv --source "tree survey 2026"     # latitude,longitude[,height_m,canopy_m,species]
  venv/bin/python -m tools.import_gis_layer geojson wards.geojson --as boundary --source "BU boundaries"
  ```
- **Buildings and roads** (from the imported map):
  - spans within 2 m of a building;
  - poles on a road centre line;
  - HT spans crossing a road, and whether either pole has `guarding` recorded.
- **Other checks:**
  - spans longer than 150 m (HT) or 100 m (LT), or shorter than 3 m;
  - LT poles more than 1.5 km from their DTC;
  - poles less than 1 m apart;
  - suspicious GPS (outside the service area, swapped, low precision, more than 5 km from the feeder's poles);
  - assets outside imported boundary polygons.
- **GPS correction suggestions:** swap latitude/longitude, or the midpoint of the connected neighbours. Each comes with a ready *move …* command, which still needs preview + confirm.

## Chat commands

| You type | What happens |
|---|---|
| *Change pole PL123 latitude to 19.1234 and longitude to 73.1234* · *Move pole asset 68 to 19.87, 75.33* · *change the location of DTC 4396115 to 19.8741, 75.3313* | preview of the move; reply **yes** / **no** or use the buttons |
| *Set pole_condition of pole asset 68 to Good* · *change pole 4675/…/001 height to 9* · *mark pole asset 68 as cut point* | attribute preview (values are checked against the column type and existing values) |
| *Set pole_height to 9 for all LT poles in 11KV CHETNA feeder where pole_height is missing* | bulk preview, one undoable change |
| *Map DTC RAMA NAGAR to feeder 11KV CHETNA* · *Assign pole asset 68 to DTC #2* · *assign pole asset 68 to feeder 11KV CHETNA* | mapping preview |
| *Remove duplicate connections in 11KV CHETNA feeder* | soft-deletes the extra records (oldest kept), undoable |
| *Undo my last change* · *undo change 1bca4756* · *redo* · *force undo …* (admin) | undo / redo |
| *Show modification history for pole asset 68* · *show my changes* | history table |
| *Find cut points in this feeder* · *Show endpoint poles in feeder 11KV CHETNA* · *Find isolated sections in Pannalalnagar substation* · *Find duplicate connections* · *Identify poles connected to multiple feeders* · *Find all disconnected LT poles* | connectivity analysis + map overlay |
| *How many outgoing connections does DTC 4396115 have?* · *Show all DTCs and their outgoing LT lines in 11 kV DUDH DAIRY feeder* | DTC outgoing lines |
| *Show the complete connectivity path from substation to pole asset 155* · *distance between pole asset 68 and pole asset 155* | trace / distance |
| *Check missing attributes for all poles in this substation* · *data quality score for each substation* · *feeder health report for 11KV CHETNA feeder* | validation |
| *Find trees within 5 m of HT lines in Pannalalnagar substation* · *Show building and road proximity in 11KV CHETNA feeder* · *Show span anomalies and gps correction suggestions in POLE FACTORY substation* | GIS analysis |
| *Compare the current feeder network with the previous version for 11 kV DUDH DAIRY feeder* | version comparison |
| *Show feeder-wise HT pole count* | per-feeder HT poles, connected vs disconnected |

"This feeder / this substation" refers to the last one named. With no scope named, the whole network is analysed. Every table in chat can be downloaded as CSV or Excel. If an edit request cannot be parsed, the local model may turn it into a structured command, but only identifiers and numbers that appear literally in your message are accepted, and the result is still only a preview.

## Security

1. `sqlguard.py` parses every free-form query with sqlglot. It allows exactly one SELECT/WITH statement and no write, DDL, COPY or INTO. Functions such as `pg_*` and `dblink` are blocked, only `public` tables are allowed, and sensitive tables (`auth_user`, `login_otps`, `django_session`, `authtoken_token`, …) are refused.
2. All database access uses the read-only role, in READ ONLY transactions with `statement_timeout` (8 s by default), and free-form queries are capped at `MAX_ROWS`.
3. Credentials stay in `.env`, which is git-ignored. The browser only talks to `/api/*` and `/tiles/*`, and errors return a generic message.
4. Writes exist only in `backend/edits.py`, through the `msedcl_editor` role, whose column-level grants make the database itself refuse anything outside the whitelist (tested). Chat or model SQL can never reach that connection. All values are bound parameters cast to the column's real type, and table/column names are checked against the live schema before use.
5. Every write needs a signed-in Editor/Administrator plus an explicit confirmation of a preview the user has seen. Nothing is ever deleted: connections are only soft-deleted, the full original rows are kept in `gis_audit.change_item.row_before`, and the event log is append-only.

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
- **Trees:** no tree inventory exists in the database; until one is imported, tree findings are the survey flags plus spans through mapped vegetation.
- **Feeders** have no geometry of their own, so they cannot be moved; DTCs move with their transformer asset.
- **Previews** are held in memory, so restarting the server discards unconfirmed previews (nothing is lost; ask again).
- **Edits through the field app** (Django) are not in this undo log; the "compare with previous version" snapshots still show their effect.

## Tests

`tests/conftest.py` points the whole suite at a **copy** of the database (`msedcl_poles_test`) whenever it exists, so tests that write can never touch production. Every write is undone by the test itself. Create or refresh the copy with:

```bash
psql -h localhost -p 5434 -U postgres -c "DROP DATABASE IF EXISTS msedcl_poles_test" -c "CREATE DATABASE msedcl_poles_test TEMPLATE msedcl_poles_v1"
TARGET_DB=msedcl_poles_test tools/apply_migrations.sh
venv/bin/python -m pytest -q tests
```

Without the copy, the read-only tests run against `msedcl_poles_v1` and the write tests are skipped.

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
| `backend/tiles.py` | Offline base maps, fonts and sprites |
| `backend/edits.py` | Audited edits: plan/preview, confirm, undo, redo, history |
| `backend/writedb.py` | The only write connection (editor role) |
| `backend/auth.py` | Users, roles, login tokens |
| `backend/graph.py` | Connectivity graph: cut points, bridges, components, trace, DTC outgoing lines, snapshots |
| `backend/validation.py` | Attribute validation and data-quality scores |
| `backend/gis_analysis.py` | Tree/building/road proximity, span and GPS anomalies, suggestions, distances |
| `backend/commands.py` | Chat commands (edits, undo/redo/history, analysis) |
| `backend/api_edit.py` | API for auth, assets, edits, analysis, export |
| `migrations/` | `001_gis_editing.sql` (+ `rollback/`) |
| `frontend/src/GisMap.jsx` | GIS map tab (MapLibre base map, editing, overlays) |
| `frontend/src/AssetPanel.jsx` | Asset attributes, connections, history, edit |
| `frontend/src/PreviewCard.jsx` | Preview + confirm card (chat and map) |
| `frontend/src/Changes.jsx` | Changes & Undo tab |
| `frontend/src/analysisLayers.js` | Analysis overlay symbols |
| `frontend/src/HierarchyView.jsx` | Hierarchy tab |
| `startup.sh` | Start script |
| `tools/prepare_offline.sh` | One-time offline preparation |
| `tools/download_offline_map.sh` | Offline street map: `extract_basemap.py` + `download_basemap_assets.py` + GIS layer import |
| `tools/apply_migrations.sh` | Applies `migrations/*.sql`, creates the editor password and `APP_SECRET` |
| `tools/users.py` | Application users |
| `tools/import_gis_layer.py` | Trees / buildings / roads / boundaries into `gis_ext` |
| `tools/recommended_indexes.sql` | Admin-only indexes and REVOKE statements |
| `.env.example` | Configuration template |
