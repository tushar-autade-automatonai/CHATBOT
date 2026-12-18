#!/usr/bin/env bash
# ONE-TIME, needs internet: offline street base map for the GIS view (MapLibre + OpenStreetMap vector tiles, Protomaps schema).
#   1. data/tiles/basemap.pmtiles  - service area (default Maharashtra) to zoom 12, street level (zoom 15) around every
#                                    substation with network data (read from the database)
#   2. data/tiles/assets/          - fonts and sprites so labels/icons render offline
#   3. gis_ext.feature             - buildings, roads, wooded/green areas and water from that map, for the GIS proximity checks
# Options are passed to tools/extract_basemap.py, e.g.  BBOX=73,18,76,20.5 DETAIL_ZOOM=16 tools/download_offline_map.sh
# Pure Python - no other tools to download. Data (c) OpenStreetMap contributors, ODbL - keep the attribution shown on the map.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && { set -a; . ./.env; set +a; }
PY=venv/bin/python
$PY -m tools.extract_basemap ${YES:+--yes} "$@"
$PY -m tools.download_basemap_assets
if [ -n "${EDIT_PASSWORD:-}" ]; then
  $PY -m tools.import_gis_layer basemap --replace || echo "(GIS reference layers not imported - run tools/apply_migrations.sh first)"
fi
echo "Done - restart ./startup.sh; the GIS map now has an offline street map."
