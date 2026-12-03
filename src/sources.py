"""Helpers for downloading and locating the open datasets used by the pipeline."""
from __future__ import annotations

from pathlib import Path

import requests

from src.common import CFG, ROOT, load_json

RAW = ROOT / "data" / "raw"


def download(url: str, dest: Path, force: bool = False) -> Path:
    """Download url to dest unless it is already there.

    The file is written under a temporary name first, so an interrupted download
    never looks like a finished one.
    """
    dest = Path(dest)
    if dest.exists() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    tmp.replace(dest)
    return dest


def height_manifest() -> dict:
    """The index that says which 2.5D height tile covers which part of UTM 43N."""
    url = CFG["data"]["heights_manifest_url"]
    return load_json(download(url, RAW / Path(url).name))


def height_tiles(bounds_utm: tuple, manifest: dict | None = None) -> list[dict]:
    """All 2.5D height tiles that overlap bounds_utm = (xmin, ymin, xmax, ymax) in EPSG:32643.

    Each tile is a dict with its file name (uri), its bounds and the URL to read it from.
    Bands in every file: 1 building_fractional_count, 2 building_height, 3 building_presence.
    """
    manifest = manifest or height_manifest()
    xmin, ymin, xmax, ymax = bounds_utm
    tiles = []
    for tileset in manifest["tilesets"]:
        for s in tileset["sources"]:
            a, dims = s["affineTransform"], s["dimensions"]
            x0, y1 = a["translateX"], a["translateY"]
            x1 = x0 + dims["width"] * a["scaleX"]
            y0 = y1 + dims["height"] * a["scaleY"]  # scaleY is negative
            if x0 < xmax and x1 > xmin and y0 < ymax and y1 > ymin:
                uri = s["uris"][0]
                tiles.append({
                    "uri": uri,
                    "bounds": (x0, y0, x1, y1),
                    "url": CFG["data"]["heights_base_url"] + uri,
                })
    return tiles
