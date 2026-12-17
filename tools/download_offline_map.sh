#!/usr/bin/env bash
# ONE-TIME, needs internet: download an offline street base map (OpenStreetMap data, Protomaps basemap) for the GIS view.
# Writes data/tiles/basemap.pmtiles; after that the map works with no internet connection.
#   BBOX=min_lon,min_lat,max_lon,max_lat (default: Maharashtra)   MAXZOOM=15 (street level; 13 = smaller file)
#   YES=1 skips the size confirmation.
# Data: (c) OpenStreetMap contributors, ODbL - keep the attribution shown on the map.
set -euo pipefail
cd "$(dirname "$0")/.."
BBOX="${BBOX:-72.6,15.6,80.9,22.1}"
MAXZOOM="${MAXZOOM:-15}"
VER="${PMTILES_VERSION:-1.31.2}"
OUT="${TILE_DIR:-data/tiles}/basemap.pmtiles"
mkdir -p tools/bin "$(dirname "$OUT")"

if [ ! -x tools/bin/pmtiles ]; then
  echo "Downloading the pmtiles tool v$VER (github.com/protomaps/go-pmtiles)..."
  tmp="$(mktemp -d)"
  curl -fL -o "$tmp/pmtiles.tgz" "https://github.com/protomaps/go-pmtiles/releases/download/v$VER/go-pmtiles_${VER}_Linux_x86_64.tar.gz"
  tar -xzf "$tmp/pmtiles.tgz" -C "$tmp" pmtiles
  mv "$tmp/pmtiles" tools/bin/pmtiles; rm -rf "$tmp"
fi

BUILD="${BUILD:-$(curl -fsS https://build-metadata.protomaps.dev/builds.json | python3 -c 'import sys,json; print(json.load(sys.stdin)[-1]["key"])')}"
SRC="https://build.protomaps.com/$BUILD"
echo "Source: $SRC   bbox: $BBOX   max zoom: $MAXZOOM"
tools/bin/pmtiles extract "$SRC" "$OUT.part" --bbox="$BBOX" --maxzoom="$MAXZOOM" --dry-run
if [ "${YES:-0}" != "1" ]; then
  read -r -p "Download this extract? [y/N] " ok
  [ "$ok" = "y" ] || [ "$ok" = "Y" ] || { echo "Cancelled."; exit 0; }
fi
tools/bin/pmtiles extract "$SRC" "$OUT.part" --bbox="$BBOX" --maxzoom="$MAXZOOM" --download-threads=4
mv "$OUT.part" "$OUT"
tools/bin/pmtiles show "$OUT" | head -20
echo "Done: $OUT - restart ./startup.sh and pick 'Streets (offline vector)' in the GIS map."
