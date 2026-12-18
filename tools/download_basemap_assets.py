"""ONE-TIME, needs internet: fonts (glyph PBFs) and sprites for the MapLibre base map, so labels and icons render offline.
Downloads from the protomaps/basemaps-assets repository (via the jsDelivr GitHub mirror) into data/tiles/assets/.

    venv/bin/python -m tools.download_basemap_assets
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.getenv("TILE_DIR", str(ROOT / "data" / "tiles"))) / "assets"
BASE = os.getenv("BASEMAP_ASSETS_URL", "https://cdn.jsdelivr.net/gh/protomaps/basemaps-assets@main")
FONTS = ["Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic"]
# Indian scripts are drawn with pre-shaped glyphs in the Unicode private-use area (57344-63743)
SCRIPT_FONTS = {"Noto Sans Devanagari Regular v1": list(range(0, 65536, 256))}
# Latin, Latin-1, Latin Extended, Greek, Cyrillic, Devanagari, punctuation, symbols, arrows, box drawing, half/full width forms
RANGES = [0, 256, 512, 768, 1024, 2304, 7680, 8192, 8448, 8704, 9472, 65024, 65280]
SPRITES = [f"{f}{s}.{e}" for f in ("light", "dark", "white", "grayscale", "black") for s in ("", "@2x") for e in ("json", "png")]


def main():
    jobs = [(f"fonts/{f}/{r}-{r + 255}.pbf") for f in FONTS for r in RANGES] + [f"sprites/v4/{s}" for s in SPRITES]
    jobs += [f"fonts/{f}/{r}-{r + 255}.pbf" for f, rs in SCRIPT_FONTS.items() for r in rs]
    c = httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "msedcl-gis-offline-assets/1.0"})

    def get(rel):
        dest = OUT / rel
        if dest.is_file() and dest.stat().st_size > 0:
            return rel, "cached"
        r = c.get(f"{BASE}/{quote(rel)}")
        if r.status_code != 200:
            return rel, f"HTTP {r.status_code}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(r.content)
        return rel, f"{len(r.content) // 1024} KB"

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(get, jobs))
    bad = [r for r in res if r[1].startswith("HTTP")]
    print(f"{len(res) - len(bad)}/{len(res)} files in {OUT}" + (f" ({len(bad)} glyph ranges do not exist upstream - normal)" if bad else ""))
    sys.exit(1 if len(bad) == len(res) else 0)


if __name__ == "__main__":
    main()
