# MSEDCL GIS Assistant — API reference

Base URL: `http://127.0.0.1:8000`. All responses are JSON unless noted. FastAPI also serves an interactive schema at `/docs`.

**Authentication.** `POST /api/auth/login` returns a token; send it as `Authorization: Bearer <token>`. Requests without a valid token are treated as an anonymous **Viewer**. The role is re-read from the database on every request, so a disabled or demoted user loses rights immediately.

| Role | Can |
|---|---|
| viewer | read everything, run analyses, create previews |
| editor | confirm changes up to 200 rows; undo/redo own changes |
| admin | up to 5,000 rows; identifier (NIN) changes; moves outside the service area or over 20 km; undo/redo anyone's change; `force` over conflicts |

**Errors:**
- `401` wrong login;
- `403` role too low;
- `404` unknown or expired;
- `409` conflict (the data changed since the preview, or since the change being undone);
- `422` invalid value. The `detail` field says why.

---

## Auth

| Method | Path | Body / query | Returns |
|---|---|---|---|
| POST | `/api/auth/login` | `{username, password}` | `{token, user:{username, display_name, role}}` |
| GET | `/api/auth/me` | – | current user (`authenticated: false` for anonymous) |

## Assets

| Method | Path | Returns |
|---|---|---|
| GET | `/api/asset/{asset_id}` | `asset` (assets row), `pole` (pole_asset row), `dtc` (DTC master row, for transformer assets), `site` (mapping with names), `connections` (both directions, with the other end's label and coordinates, deleted ones flagged), `history` (last 10 changes), `editable` field lists |
| GET | `/api/asset-fields/{pole_asset\|distribution_transformer_master}` | editable fields with their type and existing values (for short text columns) |
| GET | `/api/search?q=` | substations, feeders, DTCs and poles by name, code, NIN, pole number, pole_number_id or asset id |

## Edits (preview → confirm)

### `POST /api/edit/preview`

Nothing is written. It returns:
- `pending_id` (valid for `PENDING_TTL_S`, default 15 min);
- `summary`, `warnings`;
- `needs_role`;
- `row_count`, `field_changes`;
- `changes[]` — `{table, row_id, asset_id, nin, label, field, old, new}`;
- `bulk`;
- `blocked` — a reason, when the change cannot be made;
- `map` — for moves: `{asset_id, before, after, distance_m}`.

| `op` | Required fields | Effect when confirmed |
|---|---|---|
| `move_asset` | `asset_id`, `lat`, `lon` | asset position (+ pole coordinate copy, + single-asset site) |
| `set_attribute` | `kind` = `pole` (`target_id` = asset id) or `dtc` (`target_id` = DTC id), `fields: {column: value}` | attribute columns; values are cast to the column type and snapped to existing spellings |
| `bulk_set_attribute` | `scope_kind` (substation/feeder/dtc), `scope_id`, `field`, `value`; optional `pole_kind` (HT/LT), `only_if` (`"missing"` or a current value) | one pole attribute on every matching pole |
| `map_dtc_feeder` | `dtc_id`, `feeder_id` | DTC feeder (+ the feeder columns of its sites); another substation needs admin |
| `map_pole` | `asset_id` and `dtc_id` or `feeder_id` | the pole's site mapping (DTC/feeder/substation columns) |
| `remove_connection` | `connection_ids[]`, `reason` | soft delete (`isDelete = true`) |

Optional `note`: free text stored with the change.

Example:
```bash
curl -s -X POST localhost:8000/api/edit/preview -H "Authorization: Bearer $T" -H 'Content-Type: application/json' \
     -d '{"op":"move_asset","asset_id":68,"lat":19.874177,"lon":75.331529}'
```

### Confirm, cancel, undo, redo

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/edit/confirm` | `{pending_id}` | `{txn_id, state:"applied", summary, rows, backup_file, map}`; `409` with `detail.stale[]` if the data changed since the preview |
| POST | `/api/edit/cancel` | `{pending_id}` | `{cancelled}` |
| POST | `/api/edit/undo` | `{txn_id?, force?}` (no id = your last applied change) | `{txn_id, state:"undone", rows, forced, map}`; `409` with `detail.conflicts[]` if a row changed afterwards |
| POST | `/api/edit/redo` | `{txn_id?, force?}` (no id = your last undone change) | `{txn_id, state:"applied", ...}` |

`txn_id` may be the full UUID or its first 8 characters.

### History and reports

| Method | Path | Query | Returns |
|---|---|---|---|
| GET | `/api/edit/history` | `asset_id`, `nin`, `actor`, `txn_id`, `limit` | `changes[]` with `items` (old/new values per row) and `events` (apply/undo/redo, who, when, forced) |
| GET | `/api/edit/report` | `format=xlsx\|csv`, `asset_id`, `txn_id`, `actor` | before/after change report file |

## Analysis (read-only)

`kind` = `all` / `substation` / `feeder` / `dtc`; `id` = the scope's id (omit for `all`).

| Method | Path | Returns |
|---|---|---|
| GET | `/api/analysis/connectivity?kind=&id=&top=` | `summary`, `components` (size, `has_source`, root), `cut_points` (poles with 2+ recorded outgoing connections: `outgoing`, `affected` = assets downstream, `affected_types`), `bridges`, `endpoints`, `junctions`, `isolated`, `duplicates`, `cross_feeder`, `no_incoming`, `reversed`, `network_breaks` |
| GET | `/api/analysis/trace/{asset_id}` | source, path (substation side → asset), `downstream` (assets losing supply if it fails), neighbours with direction |
| GET | `/api/analysis/dtc/{dtc_id}/outgoing` | outgoing LT lines (first asset, poles, end poles, length, recorded direction), HT feed |
| GET | `/api/analysis/validation?kind=&id=&sample=` | `score`, `pole_checks[]`, `dtc_checks[]` (`key`, `label`, `severity`, `count`, sample assets with `detail`), `missing_attributes[]` |
| GET | `/api/analysis/scores` | data-quality score per substation with network data |
| GET | `/api/analysis/feeder/{id}/health` | validation + connectivity summary of one feeder |
| GET | `/api/analysis/gis?topic=trees\|proximity\|anomalies&kind=&id=` | see below; optional `ht_m`, `lt_m`, `building_m`, `road_m`, `limit` |
| GET | `/api/analysis/gis/report?topic=&kind=&id=&format=xlsx\|csv` | the GIS findings as a file (one row per finding, with its basis) |
| GET | `/api/analysis/distance?a=&b=` | straight-line metres and length along the recorded network |
| GET | `/api/analysis/compare?kind=&id=&snapshot_id=` | current network vs a stored version: connections added/removed, assets added/removed/moved, changes since |
| POST | `/api/analysis/snapshot` | `{kind, id}` (editor): store the current version |

GIS `topic` results:
- **`trees`:** `survey_flagged_poles` (database), `spans_through_vegetation`, `trees_near_lines`, `trees_near_poles` (gis), `tree_inventory.loaded`.
- **`proximity`:** `lines_near_buildings`, `poles_on_road`, `ht_road_crossings` (with `unguarded`), `outside_boundaries` (when boundaries are imported).
- **`anomalies`:** `long_spans`, `short_spans`, `dtc_far_poles`, `overlapping`, `suspicious_gps`, `gps_suggestions` (each with a ready `command`).

Every section carries `basis` = `database` or `gis`.

## Export

`POST /api/export` with `{columns[], rows[][], format: "xlsx"|"csv", title}` returns the file. Cells starting with `= + - @` are neutralised, so spreadsheet formulas are never executed.

## Chat

`POST /api/chat` with `{message, session_id?}`; send the Bearer token for edits. The response adds these to the existing fields:
- `pending`: a preview (as above) waiting for "yes"/"no" or the Confirm button;
- `refresh`: data changed, reload views;
- `user`.

## Unchanged endpoints

`/api/health` (now also reports `editing`), `/api/dashboard`, `/api/filters`, `/api/report`, `/api/map`, `/api/map/substations`, `/api/network/*`, `/api/hierarchy/*`, `/api/pole`, `/api/tiles/status`, `/tiles/basemap.pmtiles`, `/tiles/assets/{fonts|sprites}/…`, `/tiles/{layer}/{z}/{x}/{y}.png`.
